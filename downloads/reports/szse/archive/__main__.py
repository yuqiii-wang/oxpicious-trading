"""SZSE financial-report archive entry point (once tier).

    python -m downloads.reports.szse.archive

The one-shot full backfill of the SZSE periodic-report corpora:

  1. SZ stock periodic reports (Q1/H1/Q3/FY PDFs + beside-the-PDF .md)
     for the importance-rank <= 1 universe → temps/szse_stock_reports/
  2. SZ ETF/fund quarterly + 半年度/年度 reports (PDFs + holdings CSVs
     + .md) → temps/szse_etf_reports/ (the SzseArchiveReports module's
     established scope: sector-OTHER ETFs + all active LOFs)

Archive mode bypasses the per-code 90-day freshness skips and paginates
each code's announcement history to exhaustion — probed codes with
fresh files but missing periods are re-checked and full histories land.
The ongoing INCREMENTAL refreshes stay with the quarterly services
(downloads.stock.szse.reports, downloads.etf.szse.reports); this
identity is a downloads_once archive job whose success satisfies its
window. Pacing inherits the configured anti-bot sleeps (180 s per PDF)
— override only via --sleep-sec when directed.
"""
from __future__ import annotations

import argparse

from downloads._common import DEFAULT_START_DATE, DownloadJob

from _common.log_setup import setup_logging  # noqa: E402
logger = setup_logging("reports_szse_archive")

# This identity's own chunk-ledger key (monitor.non_daily_progress /
# non_daily_task_state) — both corpora of the archive share it.
SERVICE = "downloads.reports.szse.archive"


class SzseFinancialReportsArchiveDownload(DownloadJob):
    """DownloadJob for the SZSE financial-report archive (stock + ETF/Fund
    corpora, one-shot full pass)."""

    title = "SZSE financial reports archive"
    description = (
        "One-shot full backfill of the SZSE periodic-report corpora "
        "(stock Q1/H1/Q3/FY PDFs + ETF/fund quarterly and 半年度/年度 "
        "reports, PDFs + CSVs + beside-the-PDF .md) for the important "
        "universe — freshness skips bypassed, pagination to exhaustion."
    )

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--codes", type=str, action="append", default=None,
            help="Process only these codes (stock bare/suffixed or ETF "
                 "bare 6-digit). Repeatable. Default: the runners' own "
                 "universes (important SZ stocks; the ETF archive scope).",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override the inter-request sleep (default: the "
                 "configured anti-bot pacing — keep unless directed).",
        )
        parser.add_argument(
            "--start-date", type=str, default=DEFAULT_START_DATE,
            help="Only reports at/after this date (default: the global backfill horizon).",
        )
        parser.add_argument(
            "--pdf-md-mode", type=str, default=None,
            choices=["markitdown", "pymupdf4llm",
                     "pymupdf4llm_llm", "hybrid"],
            help="The PDF→Markdown lane for the beside-the-PDF .md. "
                 "Default: each corpus's own lane (stock reports "
                 "pymupdf4llm — the exact-text lane the financial_report "
                 "parser builds on; ETF/fund reports hybrid — markitdown "
                 "bulk + pymupdf4llm exact on the holder pages).",
        )

    def run(self) -> None:
        from _common.non_daily_progress import MultiCorpusRun
        from downloads.stock.szse.reports.runner import SzseStockReports
        from downloads.etf.szse.archive.reports import SzseArchiveReports

        logger.info(
            "[archive] SZSE financial reports: stocks first, then the "
            "ETF/fund corpus (archive mode: no freshness skip, full "
            "pagination)"
        )
        stocks = SzseStockReports()
        funds = SzseArchiveReports()
        stock_universe = stocks.load_universe(codes=self.args.codes)
        fund_universe = funds.load_universe(etf_codes=self.args.codes)
        # ONE chunk ledger for both corpora (monitor.non_daily_progress,
        # under this identity): the stocks' and the funds' codes are
        # namespaced apart (stock:<code> / etf:<code>), so a resume
        # across chain passes keeps every corpus's progress, and the run
        # header closes once, after the last corpus.
        run = MultiCorpusRun.open(SERVICE, "code", {
            "stock": [code for (code, _name) in stock_universe if code],
            "etf": [code for (code, _name) in fund_universe if code],
        })
        success = False
        try:
            stock_result = stocks.run(
                sleep_sec=self.args.sleep_sec,
                start_date=self.args.start_date,
                pdf_md_mode=self.args.pdf_md_mode or "pymupdf4llm",
                archive=True,
                universe=stock_universe,
                ledger=run.corpus("stock"),
            )
            logger.info("[archive] szse stock reports: %s", stock_result)

            etf_result = funds.download_szse_etf_reports(
                sleep_sec=self.args.sleep_sec,
                start_date=self.args.start_date,
                include_holders_reports=True,
                pdf_md_mode=self.args.pdf_md_mode or "hybrid",
                archive=True,
                service=SERVICE,
                universe=fund_universe,
                ledger=run.corpus("etf"),
            )
            logger.info("[archive] szse etf/fund reports: %s", etf_result)
            success = (stock_result.get("failed", 0) == 0
                       and etf_result.get("failed", 0) == 0)
        finally:
            # a failed / aborted pass keeps its done chunks: the next
            # chain pass resumes past them
            run.finish(success=success)


if __name__ == "__main__":
    SzseFinancialReportsArchiveDownload().execute()
