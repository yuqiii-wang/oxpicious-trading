"""SSE fund periodic-report downloader entry point.

    python -m downloads.etf.sse.reports

Downloads the 半年度/年度 reports of the IMPORTANT SS ETFs as PDFs into
temps/sse_fund_reports/<code>/ — holder tables (前十名基金份额持有人)
live only in these reports; the quarterly fund reports carry none.
"""
from __future__ import annotations

import argparse

from downloads._common import DEFAULT_START_DATE, DownloadJob

from _common.log_setup import setup_logging  # noqa: E402
logger = setup_logging("sse_fund_reports")


class SseEtfReportsDownload(DownloadJob):
    """DownloadJob for the SSE fund periodic-report sweep."""

    title = "SSE fund reports"
    description = (
        "Download 半年度/年度 report PDFs of the IMPORTANT SS ETFs "
        "(importance rank <= 1) — the holder-table corpus for the parser."
    )

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--codes", type=str, action="append", default=None,
            help="Process only this ETF code (bare or suffixed). Repeatable. "
                 "Default: the importance-rank <= 1 active SS ETF universe.",
        )
        parser.add_argument(
            "--max-codes", type=int, default=None,
            help="Limit to N ETFs (dev/testing).",
        )
        parser.add_argument(
            "--start-date", type=str, default=DEFAULT_START_DATE,
            help="Only reports at/after this date (default: the global backfill horizon).",
        )
        parser.add_argument(
            "--end-date", type=str, default=None,
            help="Announcement window end (default: today).",
        )
        parser.add_argument(
            "--include-quarterly", action="store_true", default=False,
            help="Also fetch quarterly reports (no holder tables inside — "
                 "off by default).",
        )
        parser.add_argument(
            "--sleep-sec", type=float, default=None,
            help="Override the inter-request sleep (default: the service "
                 "external_request_config row).",
        )
        parser.add_argument(
            "--out-root", type=str, default=None,
            help="Override the output root directory.",
        )
        parser.add_argument(
            "--pdf-md-mode", type=str, default="hybrid",
            choices=["markitdown", "pymupdf4llm", "pymupdf4llm_llm",
                     "hybrid"],
            help="The PDF→Markdown lane for the beside-the-PDF .md "
                 "(default: hybrid — NO LLM, markitdown bulk + pymupdf4llm "
                 "exact on the holder-section pages; pymupdf4llm = the "
                 "whole-document exact-text lane; pymupdf4llm_llm = the "
                 "local-model host's PDF-Extract-Kit layout + table lane).",
        )

    def run(self) -> None:
        from downloads.etf.sse.reports.runner import SseEtfReports

        result = SseEtfReports().run(
            codes=self.args.codes,
            max_codes=self.args.max_codes,
            sleep_sec=self.args.sleep_sec,
            start_date=self.args.start_date,
            end_date=self.args.end_date,
            include_quarterly=self.args.include_quarterly,
            out_root=self.args.out_root,
            pdf_md_mode=self.args.pdf_md_mode,
        )
        logger.info(result)


if __name__ == "__main__":
    SseEtfReportsDownload().execute()
