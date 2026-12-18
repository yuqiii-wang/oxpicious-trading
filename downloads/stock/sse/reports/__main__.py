"""SSE stock periodic-report downloader entry point.

    python -m downloads.stock.sse.reports

Downloads the periodic reports (季度报告 / 半年度报告 / 年度报告) of the
IMPORTANT SS stocks as PDFs into temps/sse_stock_reports/<code>/ — the
source corpus the builds.financial_report parser reads the 前十大股东
tables from. No CSV extraction happens here (the parser owns PDF→MD).
"""
from __future__ import annotations

import argparse

from downloads._common import DEFAULT_START_DATE, DownloadJob

from _common.log_setup import setup_logging  # noqa: E402
logger = setup_logging("sse_stock_reports")


class SseStockReportsDownload(DownloadJob):
    """DownloadJob for the SSE stock periodic-report sweep."""

    title = "SSE stock reports"
    description = (
        "Download periodic-report PDFs (quarterly/half-year/annual) of the "
        "IMPORTANT SS stocks (importance rank <= 1) for the holder parser."
    )

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--codes", type=str, action="append", default=None,
            help="Process only this stock code (bare or suffixed). "
                 "Repeatable. Default: the importance-rank <= 1 SS universe.",
        )
        parser.add_argument(
            "--max-codes", type=int, default=None,
            help="Limit to N stocks (dev/testing).",
        )
        parser.add_argument(
            "--start-date", type=str, default=DEFAULT_START_DATE,
            help="Only reports at/after this date (default: the global backfill horizon).",
        )
        parser.add_argument(
            "--end-date", type=str, default=None,
            help="Bulletin window end (default: today).",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override the inter-request sleep (default: the service "
                 "external_request_config row's list pacing; the PDF "
                 "downloads keep the 180s = 3 min per PDF task cadence "
                 "unless overridden here too).",
        )
        parser.add_argument(
            "--out-root", type=str, default=None,
            help="Override the output root directory.",
        )
        parser.add_argument(
            "--pdf-md-mode", type=str, default="pymupdf4llm",
            choices=["markitdown", "pymupdf4llm", "pymupdf4llm_llm",
                     "hybrid"],
            help="The PDF→Markdown lane for the beside-the-PDF .md "
                 "(default: pymupdf4llm — the SSE listed-company layout "
                 "mangles under markitdown: the hybrid lane's bulk half "
                 "produced unparseable holder tables (the 2026-12-13 "
                 "600000 probe's Q3/FY misses) while the whole-document "
                 "pymupdf4llm lane parses cleanly; the archive pins the "
                 "same lane).",
        )

    def run(self) -> None:
        from downloads.stock.sse.reports.runner import SseStockReports

        result = SseStockReports().run(
            codes=self.args.codes,
            max_codes=self.args.max_codes,
            sleep_sec=self.args.sleep_sec,
            start_date=self.args.start_date,
            end_date=self.args.end_date,
            out_root=self.args.out_root,
            pdf_md_mode=self.args.pdf_md_mode,
        )
        logger.info(result)


if __name__ == "__main__":
    SseStockReportsDownload().execute()
