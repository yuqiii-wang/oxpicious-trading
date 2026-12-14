"""Download SSE listed-company periodic reports (股票定期报告) as PDFs.

Workflow per stock:
  1. GET the company-bulletin JSONP — the query the COMPANY_CODE=<code>
     company-info page drives (公司公告 tab):

         GET https://query.sse.com.cn/security/stock/
             queryCompanyBulletinNew.do
             ?jsonCallBack=jQuery1&isPagination=true
             &pageHelp.pageSize=50&pageHelp.pageNo=<page>
             &pageHelp.beginPage=<page>&pageHelp.endPage=<page>
             &BEGIN_DATE=<start>&END_DATE=<end>&SECURITY_CODE=<code>
             &TITLE=&BULLETIN_TYPE=

     The list params are UPPERCASE (the lowercase spellings echo back but
     match nothing) and the page advance rides pageHelp.beginPage —
     pageHelp.pageNo alone is IGNORED by this endpoint and
     pageHelp.cacheSize collapses the page to that many groups
     (2026-12-13 probes). Rows:
     {BULLETIN_TYPE_DESC, TITLE, SSEDATE, URL, SECURITY_NAME, ...}
     newest-first, grouped per announcement date; pagination in pageHelp
     (pageCount / total).
  2. Filter rows to the FULL periodic reports — BULLETIN_TYPE_DESC in
     {年报, 半年报, 一季报, 三季报} AND the contiguous report-title match
     (年度报告 / 半年度报告|中期报告 / 第[一1]季度报告 / 第[三3]季度报告),
     excluding the shared summary/correction tokens. The type gate alone
     is not enough: companion documents (半年度财务审阅报告, 年度内部控制
     评价报告, 年度审计报告, …) carry the same 年报/半年报 type codes.
  3. Download each report PDF (cache-first skip) from
     static.sse.com.cn + URL, paced at PDF_SLEEP_SEC (180s — 3 minutes
     per one PDF task, user-directed 2026-12-02). The
     /disclosure/listedinfo/ paths sit behind the Aliyun acw_sc__v2 JS
     challenge — solved in-process (_acw.AcwScV2Challenge; the 1-hour
     cookie covers the whole sweep).
  4. Convert every report PDF to its beside-the-PDF Markdown
     (``_common.pdf_to_md`` — the mode is a passed argument,
     ``pdf_md_mode``) — the download tier owns the conversion;
     builds.financial_report only reads the .md corpus.

No CSV extraction happens here — the holder tables inside the PDFs are
parsed by builds.financial_report, which reads these .md files from
temps/sse_stock_reports/.

Universe: the IMPORTANT SS stocks — importance rank <= 1 of
stats.sec_importance_ranks (the same loader the holders sweep uses;
user-directed 2026-12-02: holders reports are downloaded for important
stocks and ETFs only, never the full universe).

Anti-bot: the external_request_config JSON row for
downloads.stock.sse.reports paces the LIST queries (8s — the holders
row's cadence; query.sse.com.cn answers JSON unchallenged); the PDF
downloads pace at PDF_SLEEP_SEC (180s per one PDF task — an explicit
--sleep-sec overrides both) and pay the acw challenge only once per
hour (the cookie's lifetime).

Output layout::

    temps/sse_stock_reports/
      600000/
        600000_2026Q3.pdf
        600000_2026H1.pdf
        600000_2025FY.pdf
        ...
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import replace
from typing import Dict, List, Optional, Tuple

import requests

from downloads._common import (
    DEFAULT_START_DATE,
    MIN_VALID_BYTES,
    AntiBotProxy,
    RunStats,
    antibot_config_for,
    build_default_session,
    is_valid_file,
    resolve_out_dir,
    service_urls,
    setup_logger,
    sleep_sec_for,
)
from downloads._common.data_definitions.stock_report import (
    EXCLUDE_TITLE_TOKENS,
    RE_YEAR,
    TAG_ORDINAL,
    StockReport,
)
from downloads.stock.sse.reports._acw import AcwScV2Challenge
from _common.pdf_to_md import DEFAULT_MODE, PdfToMarkdown, PdfToMdMode
from _common.non_daily_progress import CorpusLedger, RunLedger

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SERVICE = "downloads.stock.sse.reports"

# Endpoint URLs — the service's external_request_config JSON row (urls
# object) is the single source; a missing role raises at the point of use.
URLS = service_urls(SERVICE)
ANN_LIST_URL = URLS["ann_list"]
PDF_BASE_URL = URLS["pdf_base"]
REFERER_PAGE = URLS["referer_page"]

PAGE_SIZE = 50
# Safety cap: 50 * 40 = 2000 announcements per stock window — a
# long-listed stock's 2020+ window carries ~35 pages (600000 probe:
# 1765 rows over 2024→2026 alone), so the SZSE runner's 20 would
# truncate archive walks. archive mode walks until the list runs dry;
# the cap only guards a runaway.
MAX_PAGES = 40

# Inter-request anti-bot sleep — resolved from the service's
# external_request_config JSON row (sleep_sec), overridable per-run with
# --sleep-sec.
SLEEP_SEC = sleep_sec_for(SERVICE)

# Per-PDF anti-bot pacing (user-directed 2026-12-02: 3 minutes per one
# PDF task) — passed per-call on the PDF downloads, overriding the row.
PDF_SLEEP_SEC = 180.0

# Challenge solve attempts per PDF — each acw response carries a fresh
# arg1, so the retry solves from its own body.
ACW_ATTEMPTS = 3

# Skip re-checking a stock when its newest file is younger than this.
# Periodic reports are published every ~3 months, so no new report can
# appear within a 90-day window (same contract as the SZSE stock
# reports sweep).
SKIP_WITHIN_SEC = 90 * 24 * 3600

logger = setup_logger("sse_stock_reports")

# query.sse.com.cn JSONP callback (the repo's sse.py convention).
JSONP_CALLBACK = "jQuery1"
_RE_JSONP = re.compile(rf"^{re.escape(JSONP_CALLBACK)}\((.*)\);?\s*$", re.S)

# The periodic-report bulletin classes of the company-bulletin API
# (BULLETIN_TYPE_DESC). Companion docs ride OTHER classes (董事会和监事会,
# 中介机构报告, 规范运作, …) — the gate drops them cheaply before the
# title match.
PERIOD_BULLETIN_TYPES = ("年报", "半年报", "一季报", "三季报")

# Full-report title shapes (contiguous). Checked H1-before-FY because
# 半年度报告 CONTAINS the 年度报告 substring.
_TITLE_H1 = re.compile(r"半\s*年\s*度报告|中期报告")
_TITLE_Q1 = re.compile(r"第?\s*[一1]\s*季度报告")
_TITLE_Q3 = re.compile(r"第?\s*[三3]\s*季度报告")
_TITLE_FY = re.compile(r"年\s*度报告")


# ---------------------------------------------------------------------------
# Universe + cache helpers
# ---------------------------------------------------------------------------

def load_important_ss_stocks(conn) -> List[Tuple[str, str]]:
    """The IMPORTANT SS stocks universe — delegated to the holders
    sweep's loader (same rank contract, same identity source)."""
    from downloads.stock.sse.holders.runner import \
        load_important_ss_stocks as _load

    return _load(conn)


def _latest_file_mtime(stock_dir, code: str) -> Optional[float]:
    """Most recent mtime of any PDF for *code* under *stock_dir* (markers
    included, so a recently-checked stock still triggers the skip)."""
    if not stock_dir.is_dir():
        return None
    prefix = f"{code}_"
    best: Optional[float] = None
    for f in stock_dir.iterdir():
        if f.name.startswith(prefix) and f.suffix == ".pdf":
            mtime = f.stat().st_mtime
            if best is None or mtime > best:
                best = mtime
    return best


def _write_empty_marker(stock_dir, code: str) -> None:
    """0-byte marker PDF so the cache-first skip skips this stock until
    SKIP_WITHIN_SEC elapses (no reports found on this run)."""
    stock_dir.mkdir(parents=True, exist_ok=True)
    (stock_dir / f"{code}_checked.pdf").write_bytes(b"")


# ---------------------------------------------------------------------------
# bulletin JSONP API + row mapping
# ---------------------------------------------------------------------------

def _headers() -> Dict[str, str]:
    return {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept": "*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": REFERER_PAGE,
    }


def _pdf_headers() -> Dict[str, str]:
    return {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept": "application/pdf,application/octet-stream,*/*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Referer": REFERER_PAGE,
    }


def _parse_jsonp(text: str) -> Dict[str, object]:
    m = _RE_JSONP.match(text.strip())
    if m:
        return json.loads(m.group(1))
    return json.loads(text)


def row_to_report(
    code: str,
    name: str,
    row: Dict[str, object],
) -> Optional[StockReport]:
    """Map one company-bulletin row to a StockReport (Q1/H1/Q3/FY).

    Filter: BULLETIN_TYPE_DESC periodic classes AND the contiguous
    full-report title match — the loose title-only classification would
    pull in the companion documents of the same classes (半年度财务审阅
    报告, 年度内部控制评价报告, …). Excludes (摘要/更新/更正/…) drop the
    summaries and revisions first. Returns None for everything else.
    """
    title = str(row.get("TITLE") or "").strip()
    title_plain = re.sub(r"<[^>]+>", "", title)
    if any(tok in title_plain for tok in EXCLUDE_TITLE_TOKENS):
        return None
    bulletin_type = str(row.get("BULLETIN_TYPE_DESC") or "")
    url_path = str(row.get("URL") or "")
    if not url_path or bulletin_type not in PERIOD_BULLETIN_TYPES:
        return None
    year_m = RE_YEAR.search(title_plain)
    if not year_m:
        return None
    year = int(year_m.group(1))
    # H1 first — 半年度报告 contains the 年度报告 substring; the quarterlies
    # are disjoint. Titles carry the PERIOD year ("2025年年度报告"
    # publishes in 2026), so the title year is already the period year.
    if _TITLE_H1.search(title_plain):
        period_tag = "H1"
    elif _TITLE_Q1.search(title_plain):
        period_tag = "Q1"
    elif _TITLE_Q3.search(title_plain):
        period_tag = "Q3"
    elif _TITLE_FY.search(title_plain):
        period_tag = "FY"
    else:
        return None
    return StockReport(
        code=code,
        name=name,
        year=year,
        ordinal=TAG_ORDINAL[period_tag],
        period_tag=period_tag,
        title=title_plain,
        publish_date=str(row.get("SSEDATE") or "")[:10],
        attach_path=url_path,
    )


def _parse_start_cutoff(start_date: str) -> Tuple[int, int]:
    """Parse YYYY-MM-DD into a (year, ordinal) cutoff for report filtering.

    Reports with (year, ordinal) strictly before the cutoff are skipped.
    """
    parts = start_date.split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return 0, 1  # no cutoff
    year, month = int(parts[0]), int(parts[1])
    # Report periods available as of a date: the newest full period.
    if month <= 3:      # Jan-Mar: FY of year-1 is the newest complete
        return year - 1, 4
    elif month <= 6:    # Apr-Jun: Q1
        return year, 1
    elif month <= 9:    # Jul-Sep: H1
        return year, 2
    return year, 3      # Oct-Dec: Q3 (FY arrives next year)


class SseStockReports:
    """The SSE stock periodic-report download orchestration."""

    def __init__(self, pdf_md_mode: PdfToMdMode = DEFAULT_MODE) -> None:
        self.pdf_to_md = PdfToMarkdown(pdf_md_mode)

    def load_bulletins_page(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
        page: int,
        begin_date: str,
        end_date: str,
    ) -> Tuple[List[Dict[str, object]], bool]:
        """Fetch one company-bulletin JSONP page. Returns (rows, more)."""
        params = {
            "jsonCallBack": JSONP_CALLBACK,
            "isPagination": "true",
            "pageHelp.pageSize": str(PAGE_SIZE),
            # Page advance rides beginPage (== endPage == pageNo): the
            # endpoint IGNORES pageHelp.pageNo alone (page 2 answered
            # page 1's rows — 2026-12-13 probes) and pageHelp.cacheSize
            # collapses the result to that many groups (cacheSize=1 →
            # one announcement group per page).
            "pageHelp.beginPage": str(page),
            "pageHelp.endPage": str(page),
            "BEGIN_DATE": begin_date,
            "END_DATE": end_date,
            "SECURITY_CODE": code,
            "TITLE": "",
            "BULLETIN_TYPE": "",
            "_": str(int(time.time() * 1000)),
        }
        resp = proxy.get(
            session, ANN_LIST_URL,
            params=params,
            headers=_headers(),
            logger=logger,
            log_tag=f"[{code} bulletin p{page}]",
        )
        if resp is None:
            logger.warning("[%s] bulletin page %d returned None", code, page)
            return [], False
        try:
            payload = _parse_jsonp(resp.text)
        except ValueError:
            logger.warning("[%s] bulletin page %d: non-JSONP response",
                           code, page)
            return [], False
        ph = payload.get("pageHelp") or {}
        data = payload.get("result") or ph.get("data") or []
        if data and isinstance(data[0], list):
            # The company-bulletin result nests per-announcement-DATE
            # groups ([rows_of_date1, rows_of_date2, …]) — flatten ONE
            # level. (The fund channel's single-page unwrap — data[0] —
            # kept only the first group: 1-2 rows per page, the
            # 2026-12-13 probe's empty sweep.)
            flattened: List[Dict[str, object]] = []
            for group in data:
                flattened.extend(group if isinstance(group, list) else [group])
            data = flattened
        total_pages = int(ph.get("pageCount") or 0)
        has_more = bool(data) and (not total_pages or page < total_pages)
        logger.info(
            "[%s] bulletin p%d: %d rows (pageCount=%s, total=%s)",
            code, page, len(data), ph.get("pageCount"), ph.get("total"),
        )
        return data, has_more

    def download_report_pdf(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        report: StockReport,
        out_dir,
        *,
        sleep_sec: Optional[float] = None,
    ):
        """Download one report PDF (cache-first; the per-PDF anti-bot
        pacing is PDF_SLEEP_SEC — 3 minutes per one PDF task; the Aliyun
        acw challenge on the listedinfo paths is solved and retried up
        to ACW_ATTEMPTS times — each challenge carries a fresh arg1, and
        the 1-hour cookie covers the rest of the sweep once one lands)."""
        out_file = out_dir / report.pdf_filename
        if is_valid_file(out_file, min_bytes=MIN_VALID_BYTES):
            logger.info("[%s] PDF cached, skipping", report.tag)
            return out_file
        pdf_url = PDF_BASE_URL + report.attach_path
        resp = proxy.get(
            session, pdf_url,
            headers=_pdf_headers(),
            sleep_sec=PDF_SLEEP_SEC if sleep_sec is None else sleep_sec,
            logger=logger,
            log_tag=f"[{report.tag} pdf]",
        )
        attempts = 0
        while resp is not None and AcwScV2Challenge.is_challenge(resp) \
                and attempts < ACW_ATTEMPTS:
            # Aliyun JS challenge (listedinfo paths): solve + arm the
            # cookie, retry unpaced — the pacing was already paid on the
            # challenge fetch. Each response carries a FRESH arg1, so a
            # re-challenged retry is solved from ITS OWN body.
            attempts += 1
            if not AcwScV2Challenge.arm(session, resp):
                break
            logger.info("[%s] acw challenge solved (attempt %d), retrying",
                        report.tag, attempts)
            resp = proxy.get(
                session, pdf_url,
                headers=_pdf_headers(),
                sleep_sec=0.0,
                logger=logger,
                log_tag=f"[{report.tag} pdf acw{attempts}]",
            )
        if resp is None:
            logger.error("[%s] PDF download failed (None response)", report.tag)
            return None
        if not resp.content.lstrip()[:5].startswith(b"%PDF"):
            # NEVER save a non-PDF body (a challenge page is ~7.4 KB and
            # would pass the size floor into the cache-first skip — the
            # 2026-12-13 probe's junk-cache bug).
            logger.warning(
                "[%s] response is not a PDF (ctype=%s, %d bytes, "
                "acw attempts=%d) — not saved",
                report.tag, resp.headers.get("Content-Type", ""),
                len(resp.content), attempts,
            )
            return None
        ctype = resp.headers.get("Content-Type", "")
        if "pdf" not in ctype.lower() and len(resp.content) < MIN_VALID_BYTES:
            logger.warning(
                "[%s] PDF response not pdf (ctype=%s, %d bytes)",
                report.tag, ctype, len(resp.content),
            )
            return None
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file.write_bytes(resp.content)
        if not is_valid_file(out_file, min_bytes=MIN_VALID_BYTES):
            logger.warning(
                "[%s] PDF saved but too small (%d bytes)",
                report.tag, len(resp.content),
            )
            out_file.unlink(missing_ok=True)
            return None
        logger.info("[%s] PDF downloaded (%d bytes)", report.tag, len(resp.content))
        return out_file

    def load_universe(self, codes: Optional[List[str]] = None,
                      max_codes: Optional[int] = None
                      ) -> List[Tuple[str, str]]:
        """The sweep's universe — (bare code, name) pairs: the explicit
        codes (suffix stripped), else the importance-rank <= 1 SS
        stocks. ``max_codes`` keeps the first N (dev/testing). The once
        archive pre-builds it to open ONE ledger over all of its
        corpora."""
        from _common.db_commons import get_db_connection

        if codes is not None:
            universe = [(str(c).split(".")[0], "") for c in codes]
        else:
            with get_db_connection() as conn:
                universe = load_important_ss_stocks(conn)
        if max_codes is not None and max_codes > 0:
            universe = universe[:max_codes]
        return [(str(code).strip(), name) for code, name in universe
                if str(code).strip()]

    def run(
        self,
        *,
        out_root: Optional[str] = None,
        codes: Optional[List[str]] = None,
        max_codes: Optional[int] = None,
        sleep_sec: Optional[float] = None,
        start_date: str = DEFAULT_START_DATE,
        end_date: Optional[str] = None,
        pdf_md_mode: PdfToMdMode = DEFAULT_MODE,
        archive: bool = False,
        universe: Optional[List[Tuple[str, str]]] = None,
        ledger: Optional[CorpusLedger] = None,
    ) -> dict:
        """Download periodic-report PDFs for the important SS stocks.

        codes: explicit bare/suffixed codes (suffix stripped); None = the
        importance-rank <= 1 SS stock universe (user-directed scope).
        pdf_md_mode: the PDF→Markdown lane for the beside-the-PDF .md
        (markitdown | pymupdf4llm | pymupdf4llm_llm | hybrid).
        archive: the one-shot BACKFILL mode (downloads.reports.sse.
            archive) — the per-code 90-day freshness skip is bypassed and
            pagination runs to exhaustion instead of stopping at the first
            page that downloads anything new, so probed codes with fresh
            files but missing periods are re-checked and full histories
            land. The default incremental mode keeps both shortcuts.
        universe: the (code, name) pairs to sweep, pre-built by the
            caller (:meth:`load_universe` — the once archive opens ONE
            ledger over all of its corpora). None = build it here.
        ledger: an archive's ledger slice to write the boundaries
            into. None = this call opens and finishes its own run.
        """
        self.pdf_to_md = PdfToMarkdown(pdf_md_mode)

        out_dir = resolve_out_dir(__file__, "sse_stock_reports", out_root)
        end_date = end_date or time.strftime("%Y-%m-%d")
        cutoff = _parse_start_cutoff(start_date)

        if universe is None:
            universe = self.load_universe(codes=codes, max_codes=max_codes)

        logger.info(
            "Starting SSE stock periodic-report download: %d stocks, "
            "window %s~%s, sleep=%.1fs, out=%s",
            len(universe), start_date, end_date, sleep_sec or SLEEP_SEC,
            out_dir,
        )

        session = build_default_session()
        # The operator override (--sleep-sec) paces BOTH the list and the
        # PDF calls; without it the list rides the config row (8s) and
        # the PDFs ride PDF_SLEEP_SEC (180s — pass None through so
        # download_report_pdf applies its constant).
        pdf_pace = sleep_sec
        if sleep_sec is None:
            sleep_sec = SLEEP_SEC
        proxy = AntiBotProxy(replace(
            antibot_config_for(SERVICE), base_sleep_sec=sleep_sec,
        ))
        stats = RunStats()
        reports_found = 0

        # The chunk ledger (monitor.non_daily_progress) under this
        # service: one chunk per code — the resume unit a killed /
        # preempted run picks up from — and one data UNIT per report
        # period inside the code's walk (UnitWalk): what is done and
        # what remains, report by report. An injected ledger (the once
        # archive) is the caller's run: never begun, never closed.
        run = (RunLedger.inject(ledger) if ledger is not None
               else RunLedger.open(
                   SERVICE, "code", [code for (code, _n) in universe if code]))
        corpus = run.corpus

        try:
            for idx, (code, name) in enumerate(universe, 1):
                if not corpus.pending(code):
                    continue
                if proxy.is_blocked(ANN_LIST_URL):
                    logger.warning("[host-blocked] query.sse.com.cn blocked")
                    break
                walk = corpus.walk(code)
                logger.info("== stock %s (%s) %d/%d ==",
                            code, name or "?", idx, len(universe))
                stock_dir = out_dir / code

                latest_mtime = None if archive else \
                    _latest_file_mtime(stock_dir, code)
                if latest_mtime is not None and \
                        (time.time() - latest_mtime) < SKIP_WITHIN_SEC:
                    logger.info(
                        "[%s] latest file %d days old (< %d days), skipping",
                        code, int((time.time() - latest_mtime) / 86400),
                        SKIP_WITHIN_SEC // 86400,
                    )
                    stats.skipped_cached += 1
                    walk.close()
                    continue

                page = 1
                n_new_total = 0
                while page <= MAX_PAGES:
                    if proxy.is_blocked(ANN_LIST_URL):
                        logger.warning("[%s] bulletin host blocked", code)
                        walk.cut("bulletin host blocked")
                        break
                    rows, has_more = self.load_bulletins_page(
                        session, proxy, code, page, start_date, end_date,
                    )
                    if not rows:
                        walk.end_of_history()
                        break

                    reports = [
                        r for r in (
                            row_to_report(code, name, row)
                            for row in rows
                        ) if r is not None
                    ]
                    in_range = [r for r in reports
                                if (r.year, r.ordinal) >= cutoff]
                    reports_found += len(in_range)
                    if not in_range:
                        # newest-first: older pages are older still
                        walk.end_of_history()
                        break

                    # The listing named these units of the code — they
                    # land in the ledger now (the plan grows as we walk).
                    walk.found(rpt.period for rpt in in_range)

                    n_new = 0
                    for rpt in in_range:
                        if proxy.is_blocked(PDF_BASE_URL):
                            logger.warning("[host-blocked] PDF CDN blocked")
                            walk.cut("PDF CDN host blocked")
                            break
                        was_cached = is_valid_file(
                            stock_dir / rpt.pdf_filename,
                            min_bytes=MIN_VALID_BYTES,
                        )
                        pdf_path = self.download_report_pdf(
                            session, proxy, rpt, stock_dir,
                            sleep_sec=pdf_pace,
                        )
                        if pdf_path is None:
                            stats.failed += 1
                            walk.failed(rpt.period, "PDF download failed")
                            continue
                        if was_cached:
                            stats.skipped_cached += 1
                        else:
                            n_new += 1
                            stats.downloaded += 1
                            stats.files.append(str(pdf_path))
                        walk.done(rpt.period)

                    n_new_total += n_new
                    # Newest-first: once something new landed we are
                    # caught up; paginate deeper only when all cached.
                    # The ledger's still-open units suspend that shortcut
                    # until they are met again (a failed report is really
                    # retried). archive mode never stops early — it walks
                    # every page in range (the full-history backfill).
                    if not has_more:
                        walk.end_of_history()
                        break
                    if not archive and walk.stop_early(n_new):
                        break
                    page += 1

                # A cut walk never writes the marker: its code was not
                # probed through, and the marker would hide it from the
                # next run's sweep for 90 days.
                if not walk.is_cut and n_new_total == 0:
                    _write_empty_marker(stock_dir, code)

                # PDF→MD conversion is the DOWNLOAD tier's job (user-directed
                # 2026-12-02): every report PDF gets its beside-the-PDF .md
                # here — newly downloaded AND cached ones still missing it
                # (the repair pass; cache-first, so converted PDFs cost
                # nothing).
                n_md = self.pdf_to_md.convert_dir(stock_dir)
                if n_md:
                    logger.info("[%s] %d report PDF(s) converted to .md",
                                code, n_md)
                # done only when nothing failed, nothing was cut and no
                # unit is left open — else failed, naming what remains
                walk.close()
        finally:
            logger.info(
                "SSE stock reports done: %s", stats,
            )
            run.finish(success=stats.failed == 0)
        return {
            "universe": len(universe),
            "reports_found": reports_found,
            "downloaded": stats.downloaded,
            "skipped_cached": stats.skipped_cached,
            "failed": stats.failed,
            "out_dir": str(out_dir),
        }
