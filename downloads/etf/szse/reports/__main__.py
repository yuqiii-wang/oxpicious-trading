"""SZSE ETF/fund periodic-report downloader entry point (quarterly tier).

    python -m downloads.etf.szse.reports

The incremental REFRESH of the SZSE ETF/fund report corpus — quarterly
reports (PDFs + holdings CSV extraction) plus the 半年度/年度 fund
reports whose 前十名基金份额持有人 tables builds.financial_report
parses, with the beside-the-PDF .md the download tier owns. This is the
dedicated quarterly identity for the reports mode: the reports refresh
used to ride `downloads.etf.szse.archive` (a freq-once identity whose
success closes its window forever — the semiannual step could never
fire after 2026-12-02). Scope/pacing/csv-extraction semantics are the
SzseArchiveReports module's own (the archive module keeps the once-tier
MARKET archive and the new downloads.reports.szse.archive once job owns
the full backfill).
"""
from __future__ import annotations

import argparse

from downloads._common import DEFAULT_START_DATE, DownloadJob

from _common.log_setup import setup_logging  # noqa: E402
logger = setup_logging("szse_etf_reports")

# The quarterly refresh's own identity — its chunk ledger's service key
# (monitor.non_daily_progress / non_daily_task_state).
SERVICE = "downloads.etf.szse.reports"


class SzseEtfReportsDownload(DownloadJob):
    """DownloadJob for the SZSE ETF/fund periodic-report quarterly
    refresh (reports mode with the holders reports always on)."""

    title = "SZSE ETF fund reports"
    description = (
        "Quarterly refresh of the SZSE ETF/fund report corpus: quarterly "
        "reports (PDFs + holdings CSVs) plus the 半年度/年度 fund reports "
        "carrying the 前十名基金份额持有人 tables, with beside-the-PDF .md "
        "(the holders corpus for builds.financial_report)."
    )

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--etf-code", type=str, action="append", default=None,
            help="Process only this ETF code (bare 6-digit). Repeatable. "
                 "Default: all SZ ETFs from DB (the module's established "
                 "scope).",
        )
        parser.add_argument(
            "--max-etfs", type=int, default=None,
            help="Limit to N ETFs (dev/testing).",
        )
        parser.add_argument(
            "--start-date", type=str, default=DEFAULT_START_DATE,
            help="Only reports at/after this date (default: the global backfill horizon).",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override sleep seconds between requests (default: the "
                 "service's external_request_config row).",
        )
        parser.add_argument(
            "--no-extract", action="store_true", default=False,
            help="Skip the PDF→holdings-CSV extraction.",
        )
        parser.add_argument(
            "--pdf-md-mode", type=str, default="hybrid",
            choices=["markitdown", "pymupdf4llm",
                     "pymupdf4llm_llm", "hybrid"],
            help="The PDF→Markdown lane for the beside-the-PDF .md "
                 "(default hybrid — markitdown bulk + pymupdf4llm exact "
                 "on the holder-section pages).",
        )

    def run(self) -> None:
        from downloads.etf.szse.archive.reports import SzseArchiveReports

        result = SzseArchiveReports().download_szse_etf_reports(
            etf_codes=self.args.etf_code,
            sleep_sec=self.args.sleep_sec,
            extract=not self.args.no_extract,
            max_etfs=self.args.max_etfs,
            start_date=self.args.start_date,
            # the corpus contract: quarterlies + 半年度/年度 + .md, always
            include_holders_reports=True,
            pdf_md_mode=self.args.pdf_md_mode,
            # THIS identity's own chunk ledger — the quarterly refresh,
            # the once archive and the legacy reports sub-command share
            # the orchestration but never a ledger
            service=SERVICE,
        )
        logger.info(result)


if __name__ == "__main__":
    SzseEtfReportsDownload().execute()
