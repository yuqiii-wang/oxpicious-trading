"""Download SSE fund periodic reports (半年报/年报) as PDFs.

SSE fund announcements are listed by the ETF公告 query:

    GET https://query.sse.com.cn/commonQuery.do
        ?jsonCallBack=jsonpCallback<N>&isPagination=true
        &sqlId=COMMON_SSE_PL_JJXX_ETFGG_L
        &pageHelp.pageSize=25&pageHelp.pageNo=1
        &pageHelp.beginPage=1&pageHelp.cacheSize=1&pageHelp.endPage=1
        &SECURITY_CODE=<bare code>&BEGIN_DATE=<...>&END_DATE=<...>
        &DATE_DESC=1&DATE_ASC=&CODE_DESC=&CODE_ASC=

Rows carry ``BULLETIN_TYPE`` (季报 / 半年报 / 年报 / 其它), ``TITLE``,
``SSEDATE`` and the static PDF ``URL``. Holder tables (前十名基金份额
持有人) live ONLY in the 半年度/年度 reports — quarterly fund reports
carry none — so the default sweep fetches 半年报 + 年报 only (quarterly
titles behind --include-quarterly for completeness).

PDFs download from static.sse.com.cn + URL — verified open (the Aliyun
bot challenge protects only the listed-company /disclosure/listedinfo/
paths, not the fund ones; 2026-12-02 probes).

Universe: the IMPORTANT SS ETFs — importance rank <= 1 ∩ active SS ETFs
(stats.sec_classification type='etf'), the user-directed holders scope.

Output layout::

    temps/sse_fund_reports/
      510300/
        510300_2026H1.pdf
        510300_2025FY.pdf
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
    StockReport,
)
from _common.pdf_to_md import (DEFAULT_MODE, PdfToMarkdown,
                               PdfToMdMode)
from _common.non_daily_progress import CorpusLedger, RunLedger

SERVICE = "downloads.etf.sse.reports"

URLS = service_urls(SERVICE)
ANN_LIST_URL = URLS["ann_list"]
PDF_BASE_URL = URLS["pdf_base"]
REFERER_PAGE = URLS["referer_page"]

JSONP_CALLBACK = "jQuery1"
_RE_JSONP = re.compile(rf"^{re.escape(JSONP_CALLBACK)}\((.*)\);?\s*$", re.S)

PAGE_SIZE = 50
MAX_PAGES = 10

SLEEP_SEC = sleep_sec_for(SERVICE)

# Per-PDF anti-bot pacing (user-directed 2026-12-02: 3 minutes per one
# PDF task) — passed per-call on the PDF downloads, overriding the row.
PDF_SLEEP_SEC = 180.0

# Skip re-checking a fund when its newest file is younger than this.
SKIP_WITHIN_SEC = 90 * 24 * 3600

# Holder lists appear ONLY in the half-year and annual reports.
HOLDER_BULLETIN_TYPES = ("半年报", "年报")

IMPORTANT_MAX_RANK = 1

logger = setup_logger("sse_fund_reports")


def load_important_ss_etfs(conn) -> List[Tuple[str, str]]:
    """Return ``[(bare_code, name), ...]`` for the IMPORTANT SS ETFs.

    Importance rank <= 1 codes that are ACTIVE SS ETFs in
    stats.sec_classification (the rank map spans all sec types; ETF and
    SS stock code spaces don't collide, but the type join keeps the
    universe honest). Names from sec_classification.
    """
    from _common.importance import (
        fetch_importance_ranks_or_empty,
        load_importance_ranks_cache,
    )

    ranks: Dict[str, int] = load_importance_ranks_cache() or (
        fetch_importance_ranks_or_empty(conn)
    )
    # the rank map keys MIXED shapes: stocks suffixed (600000.SS), ETFs
    # BARE (510300) — normalize everything to bare before the join with
    # sec_classification's bare ETF codes (the suffixed-only lookup
    # matched nothing: the scope was always empty, 2026-12-04 fix; the
    # type='etf' filter below keeps the universe honest).
    ranked_bare: Dict[str, int] = {}
    for code, rank in ranks.items():
        if rank > IMPORTANT_MAX_RANK:
            continue
        bare = code[:-3] if code.endswith(".SS") else code
        ranked_bare[bare] = rank
    etf_names: Dict[str, str] = {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT DISTINCT ON (code) code, name "
            "FROM stats.sec_classification "
            "WHERE type = 'etf' AND exchange = 'SS' AND is_active = TRUE "
            "ORDER BY code, parent_index_is_primary DESC"
        )
        for code, name in cur.fetchall():
            etf_names[code] = name or ""
    universe = sorted(
        ((code, etf_names.get(code, ""))
         for code in ranked_bare if code in etf_names),
        key=lambda cr: (ranked_bare[cr[0]], cr[0]),
    )
    logger.info(
        "Loaded %d IMPORTANT SS ETFs (importance rank <= %d ∩ active "
        "sec_classification etf).", len(universe), IMPORTANT_MAX_RANK,
    )
    return universe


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
    *,
    include_quarterly: bool,
) -> Optional[StockReport]:
    """Map one ETFGG_L announcement row to a StockReport (H1/FY/quarterly).

    Filter: BULLETIN_TYPE 半年报/年报 (holders reports); 季报 only when
    *include_quarterly*. Unknown types (其它) fall through to the title
    regex so mislabeled periodic reports still land. Returns None for
    everything else (corrections, prospectus updates, ...).
    """
    title = str(row.get("TITLE") or "").strip()
    title_plain = re.sub(r"<[^>]+>", "", title)
    if any(tok in title_plain for tok in EXCLUDE_TITLE_TOKENS):
        return None
    bulletin_type = str(row.get("BULLETIN_TYPE") or "")
    url = str(row.get("URL") or "")
    if not url:
        return None
    year_m = RE_YEAR.search(title_plain)
    if not year_m:
        return None
    year = int(year_m.group(1))
    period: Optional[Tuple[int, str]] = None
    if bulletin_type == "半年报" or "半年度报告" in title_plain:
        period = (year, "H1")
    elif bulletin_type == "年报" or re.search(r"年\s*度报告", title_plain):
        # An annual report published in year Y covers year Y-1 — but SSE
        # titles carry the PERIOD year ("2025年年度报告" published 2026),
        # so the title year is already the period year.
        period = (year, "FY")
    elif include_quarterly and (
        bulletin_type == "季报" or "季度报告" in title_plain
    ):
        m = re.search(r"第\s*([一二三四1-4])\s*季度", title_plain)
        if not m:
            return None
        q = {"一": 1, "二": 2, "三": 3, "四": 4}.get(
            m.group(1), int(m.group(1)) if m.group(1).isdigit() else 0)
        if q < 1 or q > 4:
            return None
        period = (year, f"Q{q}")
    if period is None:
        return None
    year_n, tag = period
    return StockReport(
        code=code,
        name=name,
        year=year_n,
        # Ordinal for the start-date cutoff: Q1 < H1 < Q3 < FY.
        ordinal={"Q1": 1, "H1": 2, "Q3": 3, "FY": 4}.get(tag, 0),
        period_tag=tag,
        title=title_plain,
        publish_date=str(row.get("SSEDATE") or "")[:10],
        attach_path=url,
    )


class SseEtfReports:
    """The SSE fund periodic-report download orchestration."""

    def __init__(self, pdf_md_mode: PdfToMdMode = DEFAULT_MODE) -> None:
        self.pdf_to_md = PdfToMarkdown(pdf_md_mode)

    def load_announcements_page(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
        page: int,
        begin_date: str,
        end_date: str,
    ) -> Tuple[List[Dict[str, object]], bool]:
        """Fetch one ETFGG_L announcement page. Returns (rows, more)."""
        params = {
            "jsonCallBack": JSONP_CALLBACK,
            "isPagination": "true",
            "sqlId": "COMMON_SSE_PL_JJXX_ETFGG_L",
            "pageHelp.pageSize": str(PAGE_SIZE),
            "pageHelp.pageNo": str(page),
            "pageHelp.beginPage": "1",
            "pageHelp.cacheSize": "1",
            "pageHelp.endPage": "1",
            "SECURITY_CODE": code,
            "BEGIN_DATE": begin_date,
            "END_DATE": end_date,
            "DATE_DESC": "1",
            "DATE_ASC": "",
            "CODE_DESC": "",
            "CODE_ASC": "",
            "_": str(int(time.time() * 1000)),
        }
        resp = proxy.get(
            session, ANN_LIST_URL,
            params=params,
            headers=_headers(),
            logger=logger,
            log_tag=f"[{code} etf-ann p{page}]",
        )
        if resp is None:
            logger.warning("[%s] etf-ann page %d returned None", code, page)
            return [], False
        try:
            payload = _parse_jsonp(resp.text)
        except ValueError:
            logger.warning("[%s] etf-ann page %d: non-JSONP response",
                           code, page)
            return [], False
        ph = payload.get("pageHelp") or {}
        data = ph.get("data") or []
        if data and isinstance(data[0], list):
            data = data[0]
        total_pages = int(ph.get("pageCount") or 0)
        has_more = bool(data) and (not total_pages or page < total_pages)
        logger.info(
            "[%s] etf-ann p%d: %d rows (pageCount=%s, total=%s)",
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
        """Download one report PDF (cache-first; per-PDF anti-bot pacing
        PDF_SLEEP_SEC — 3 minutes per one PDF task). Returns the path or
        None (the beside-the-PDF .md conversion runs in the per-code
        sweep's repair pass)."""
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
        if resp is None:
            logger.error("[%s] PDF download failed (None response)", report.tag)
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
        ETFs. ``max_codes`` keeps the first N (dev/testing). The once
        archive pre-builds it to open ONE ledger over both of its
        corpora."""
        from _common.db_commons import get_db_connection

        if codes is not None:
            universe = [(str(c).split(".")[0], "") for c in codes]
        else:
            with get_db_connection() as conn:
                universe = load_important_ss_etfs(conn)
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
        include_quarterly: bool = False,
        pdf_md_mode: PdfToMdMode = DEFAULT_MODE,
        archive: bool = False,
        universe: Optional[List[Tuple[str, str]]] = None,
        ledger: Optional[CorpusLedger] = None,
    ) -> dict:
        """Download 半年报/年报 PDFs for the important SS ETFs.

        pdf_md_mode: the PDF→Markdown lane for the beside-the-PDF .md
        (markitdown | pymupdf4llm | pymupdf4llm_llm | hybrid).
        archive: the one-shot BACKFILL mode (downloads.reports.sse.
        archive) — the per-code 90-day freshness skip is bypassed and
        pagination runs to exhaustion instead of stopping at the first
        page that downloads anything new, so probed codes with fresh
        files but missing periods are re-checked and full histories
                land. The default incremental mode keeps both shortcuts.
            universe: the (code, name) pairs to sweep, pre-built by the
                caller (:meth:`load_universe` — the once archive opens
                ONE ledger over both its corpora). None = build it here.
            ledger: an archive's ledger slice to write the boundaries
                into. None = this call opens and finishes its own run.
        """
        self.pdf_to_md = PdfToMarkdown(pdf_md_mode)

        out_dir = resolve_out_dir(__file__, "sse_fund_reports", out_root)
        end_date = end_date or time.strftime("%Y-%m-%d")
        cutoff = _parse_start_cutoff(start_date)

        if universe is None:
            universe = self.load_universe(codes=codes, max_codes=max_codes)

        logger.info(
            "Starting SSE fund periodic-report download: %d ETFs, window "
            "%s~%s, include_quarterly=%s, sleep=%.1fs, out=%s",
            len(universe), start_date, end_date, include_quarterly,
            sleep_sec or SLEEP_SEC, out_dir,
        )

        session = build_default_session()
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
                logger.info("== ETF %s (%s) %d/%d ==",
                            code, name or "?", idx, len(universe))
                etf_dir = out_dir / code

                latest_mtime = None if archive else \
                    _latest_file_mtime(etf_dir, code)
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
                        walk.cut("annList host blocked")
                        break
                    rows, has_more = self.load_announcements_page(
                        session, proxy, code, page, start_date, end_date,
                    )
                    if not rows:
                        walk.end_of_history()
                        break
                    reports = [
                        r for r in (
                            row_to_report(code, name, row,
                                          include_quarterly=include_quarterly)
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
                            etf_dir / rpt.pdf_filename,
                            min_bytes=MIN_VALID_BYTES,
                        )
                        pdf_path = self.download_report_pdf(
                            session, proxy, rpt, etf_dir,
                            sleep_sec=sleep_sec,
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
                    # Incremental mode stops at the first page that
                    # downloaded anything new (newest-first catch-up);
                    # the ledger's still-open units suspend that shortcut
                    # until they are met again (a failed report is really
                    # retried). archive mode walks every page in range
                    # (the full-history backfill).
                    if not has_more:
                        walk.end_of_history()
                        break
                    if not archive and walk.stop_early(n_new):
                        break
                    page += 1

                # PDF→MD conversion is the DOWNLOAD tier's job
                # (user-directed 2026-12-02): every report PDF gets its
                # beside-the-PDF .md here — newly downloaded AND cached
                # ones still missing it (repair pass; cache-first).
                n_md = self.pdf_to_md.convert_dir(etf_dir)
                if n_md:
                    logger.info("[%s] %d report PDF(s) converted to .md",
                                code, n_md)
                # done only when nothing failed, nothing was cut and no
                # unit is left open — else failed, naming what remains
                walk.close()
        finally:
            logger.info("SSE fund reports done: %s", stats)
            run.finish(success=stats.failed == 0)
        return {
            "universe": len(universe),
            "reports_found": reports_found,
            "downloaded": stats.downloaded,
            "skipped_cached": stats.skipped_cached,
            "failed": stats.failed,
            "out_dir": str(out_dir),
        }


def _latest_file_mtime(etf_dir, code: str) -> Optional[float]:
    if not etf_dir.is_dir():
        return None
    prefix = f"{code}_"
    best: Optional[float] = None
    for f in etf_dir.iterdir():
        if f.name.startswith(prefix) and f.suffix == ".pdf":
            mtime = f.stat().st_mtime
            if best is None or mtime > best:
                best = mtime
    return best


def _parse_start_cutoff(start_date: str) -> Tuple[int, int]:
    """Parse YYYY-MM-DD into a (year, ordinal) cutoff (H1 publishes ~Aug,
    FY ~Mar of the next year; see the SZSE stock runner's mapping)."""
    parts = start_date.split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return 0, 1
    year, month = int(parts[0]), int(parts[1])
    if month <= 3:
        return year - 1, 4
    elif month <= 6:
        return year, 1
    elif month <= 9:
        return year, 2
    return year, 3
