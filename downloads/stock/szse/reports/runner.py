"""Download SZSE listed-company periodic reports (股票定期报告) as PDFs.

Workflow per stock:
  1. POST the annList API (fixed_disc channel — the listed-company
     定期报告 channel; body shape differs from the fund channel: seDate /
     searchKey are ARRAYS, the stock filter is the ``stock`` array).
  2. Filter rows to full periodic reports (季度报告 / 半年度报告 /
     年度报告, excluding summaries / corrections).
  3. Download each report PDF (cache-first skip) from disc.szse.cn via
     attachPath, paced at PDF_SLEEP_SEC (180s — 3 minutes per one PDF
     task, user-directed).
  4. Convert every report PDF to its beside-the-PDF Markdown
     (``_common.pdf_to_md`` — the mode is a passed argument,
     ``pdf_md_mode``; default ``pymupdf4llm``) — the download tier owns
     the conversion; builds.financial_report only reads the .md corpus.

No CSV extraction happens here — the holder tables inside the PDFs are
parsed by builds.financial_report, which reads these .md files from
temps/szse_stock_reports/.

Universe: the IMPORTANT SZ stocks — importance rank <= 1 of
stats.sec_importance_ranks (the hand-curated importance_rules JSONs),
read cache-first via the ``_common.importance`` download-tier contract.
User-directed 2026-12-02: holders reports are downloaded for important
stocks and ETFs only, never the full universe.

Anti-bot: the external_request_config JSON row for
downloads.stock.szse.reports paces at 180s (3 minutes per one PDF task,
user-directed 2026-12-02) — the SZSE disclosure endpoint blocks on
request volume.

Output layout::

    temps/szse_stock_reports/
      000002/
        000002_2026Q3.pdf
        000002_2026H1.pdf
        000002_2025FY.pdf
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
from _common.pdf_to_md import (DEFAULT_MODE, PdfToMarkdown,
                               PdfToMdMode)
from _common.non_daily_progress import CorpusLedger, RunLedger
from downloads.stock.szse.reports.data_definitions import StockReport

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

SERVICE = "downloads.stock.szse.reports"

# Endpoint URLs — the service's external_request_config JSON row (urls
# object) is the single source; a missing role raises at the point of use.
URLS = service_urls(SERVICE)
ANL_LIST_URL = URLS["anl_list"]
PDF_BASE_URL = URLS["pdf_base"]
REFERER_PAGE = URLS["referer_page"]
REFERER_PDF = URLS.get("referer_pdf", REFERER_PAGE)

PAGE_SIZE = 50
MAX_PAGES = 20  # safety cap: 50 * 20 = 1000 announcements per stock

# Inter-request anti-bot sleep — resolved from the service's
# external_request_config JSON row (sleep_sec), overridable per-run with
# --sleep-sec.
SLEEP_SEC = sleep_sec_for(SERVICE)

# Per-PDF anti-bot pacing (user-directed 2026-12-02: 3 minutes per one
# PDF task) — passed per-call on the PDF downloads, overriding the row.
PDF_SLEEP_SEC = 180.0

# Skip re-checking a stock when its newest file is younger than this.
# Periodic reports are published every ~3 months, so no new report can
# appear within a 90-day window (same contract as the ETF reports mode).
SKIP_WITHIN_SEC = 90 * 24 * 3600

logger = setup_logger("szse_stock_reports")


# ---------------------------------------------------------------------------
# Universe + cache helpers
# ---------------------------------------------------------------------------

IMPORTANT_MAX_RANK = 1


def load_important_sz_stocks(conn) -> List[Tuple[str, str]]:
    """Return ``[(bare_code, name), ...]`` for the IMPORTANT SZ stocks.

    Important = importance rank <= 1 (the curated importance_rules stock
    JSONs, materialized into stats.sec_importance_ranks). The rank map is
    read cache-first (temps/importance/sec_importance_ranks.json) with the
    DB table as fallback — the ``_common.importance`` download-tier
    contract. Names resolve from the latest SZ ``stock_identity`` snapshot;
    ordered by (importance_rank, code) so interrupted sweeps have covered
    the mega-heavyweights first.
    """
    from _common.importance import (
        fetch_importance_ranks_or_empty,
        load_importance_ranks_cache,
    )

    ranks: Dict[str, int] = load_importance_ranks_cache() or (
        fetch_importance_ranks_or_empty(conn)
    )
    ranked: List[Tuple[str, int]] = sorted(
        ((code, rank) for code, rank in ranks.items()
         if rank <= IMPORTANT_MAX_RANK and code.endswith(".SZ")),
        key=lambda cr: (cr[1], cr[0]),
    )
    if not ranked:
        logger.warning(
            "importance rank map empty (no cache, DB unavailable?) — no "
            "important SZ stocks resolved, nothing to sweep",
        )
        return []
    codes = [code for code, _rank in ranked]

    names: Dict[str, str] = {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT MAX(date) FROM stats.stock_identity WHERE exchange = 'SZ'"
        )
        latest_id_date = cur.fetchone()[0]
        if latest_id_date is not None:
            cur.execute(
                "SELECT code, name FROM stats.stock_identity "
                "WHERE code = ANY(%s) AND date = %s",
                (codes, latest_id_date),
            )
            names = {code: name or "" for code, name in cur.fetchall()}

    stocks = [(code.split(".")[0], names.get(code, "")) for code in codes]
    logger.info(
        "Loaded %d IMPORTANT SZ stocks (importance rank <= %d) — holders "
        "reports cover only these (user-directed 2026-12-02).",
        len(stocks), IMPORTANT_MAX_RANK,
    )
    return stocks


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
# annList API (fixed_disc channel) + PDF download
# ---------------------------------------------------------------------------

def _build_annlist_headers() -> Dict[str, str]:
    return {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/126.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Content-Type": "application/json; charset=UTF-8",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": REFERER_PAGE,
        "Origin": "https://www.szse.cn",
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
        "Referer": REFERER_PDF,
    }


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


class SzseStockReports:
    """The SZSE stock periodic-report download orchestration."""

    def __init__(self, pdf_md_mode: PdfToMdMode = DEFAULT_MODE) -> None:
        self.pdf_to_md = PdfToMarkdown(pdf_md_mode)

    def load_reports_page(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        code: str,
        page: int,
        start_date: str,
        end_date: str,
    ) -> Tuple[List[dict], bool]:
        """Fetch one annList page (fixed_disc channel). Returns (rows, more)."""
        headers = _build_annlist_headers()
        body = {
            "seDate": [start_date, end_date],
            "searchKey": [],
            "channelCode": ["fixed_disc"],
            "stock": [code],
            "pageSize": PAGE_SIZE,
            "pageNum": page,
        }
        resp = proxy.post(
            session, ANL_LIST_URL,
            params={"random": str(time.time())},
            data=json.dumps(body),
            headers=headers,
            logger=logger,
            log_tag=f"[{code} annList p{page}]",
        )
        if resp is None:
            logger.warning("[%s] annList page %d returned None", code, page)
            return [], False
        try:
            j = resp.json()
        except ValueError:
            logger.warning("[%s] annList page %d: non-JSON response", code, page)
            return [], False
        head = j[0] if isinstance(j, list) and j else j
        if not isinstance(head, dict):
            return [], False
        md = head.get("metadata") or {}
        rows = head.get("data") or head.get("rows") or []
        pagecount = int(md.get("pagecount") or 0)
        has_more = bool(rows) and (not pagecount or page < pagecount)
        logger.info(
            "[%s] annList p%d: %d rows (pagecount=%s, recordcount=%s)",
            code, page, len(rows), md.get("pagecount"), md.get("recordcount"),
        )
        return rows, has_more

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
        pacing is PDF_SLEEP_SEC — 3 minutes per one PDF task) and
        convert it to the beside-the-PDF .md the parser reads."""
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
        codes (suffix stripped), else the importance-rank <= 1 SZ
        stocks. ``max_codes`` keeps the first N (dev/testing). The once
        archive pre-builds it to open ONE ledger over both of its
        corpora."""
        from _common.db_commons import get_db_connection

        if codes is not None:
            universe = [(str(c).split(".")[0], "") for c in codes]
        else:
            with get_db_connection() as conn:
                universe = load_important_sz_stocks(conn)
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
        """Download periodic-report PDFs for the important SZ stocks.

        codes: explicit bare/suffixed codes (suffix stripped); None = the
        importance-rank <= 1 SZ stock universe (user-directed scope).
        pdf_md_mode: the PDF→Markdown lane for the beside-the-PDF .md
        (markitdown | pymupdf4llm | pymupdf4llm_llm | hybrid).
        archive: the one-shot BACKFILL mode (downloads.reports.szse.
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

        out_dir = resolve_out_dir(__file__, "szse_stock_reports", out_root)
        end_date = end_date or time.strftime("%Y-%m-%d")
        cutoff = _parse_start_cutoff(start_date)

        if universe is None:
            universe = self.load_universe(codes=codes, max_codes=max_codes)

        logger.info(
            "Starting SZSE stock periodic-report download: %d stocks, "
            "window %s~%s, sleep=%.1fs, out=%s",
            len(universe), start_date, end_date, sleep_sec or SLEEP_SEC,
            out_dir,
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
                if proxy.is_blocked(ANL_LIST_URL):
                    logger.warning("[host-blocked] szse.cn blocked, stopping")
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
                    if proxy.is_blocked(ANL_LIST_URL):
                        logger.warning("[%s] annList host blocked", code)
                        walk.cut("annList host blocked")
                        break
                    rows, has_more = self.load_reports_page(
                        session, proxy, code, page, start_date, end_date,
                    )
                    if not rows:
                        walk.end_of_history()
                        break

                    reports = [
                        r for r in (
                            StockReport.from_title(
                                code, name,
                                re.sub(r"<[^>]+>", "",
                                       str(row.get("title") or "").strip()),
                                str(row.get("attachPath") or ""),
                                str(row.get("publishTime") or "")[:10],
                            )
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
                "SZSE stock reports done: %s", stats,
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
