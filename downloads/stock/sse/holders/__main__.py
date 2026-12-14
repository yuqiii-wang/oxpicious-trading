"""SSE stock top-10 shareholder downloader entry point.

    python -m downloads.stock.sse.holders

Fetches each IMPORTANT SS stock's CURRENT top-10 shareholder snapshot
(the company-info page's structured XBRL query — no PDFs) into
temps/sse_stock_holders/<code>.json for builds.financial_report.
"""
from __future__ import annotations

import argparse

from downloads._common import DownloadJob

from _common.log_setup import setup_logging  # noqa: E402
logger = setup_logging("sse_stock_holders")


class SseStockHoldersDownload(DownloadJob):
    """DownloadJob for the SSE stock top-10-holder sweep."""

    title = "SSE stock holders"
    description = (
        "Fetch the IMPORTANT SS stocks' (importance rank <= 1) current "
        "top-10 shareholder snapshots (XBRL structured API, latest only)."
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
            "--sleep-sec", type=float, default=None,
            help="Override the inter-request sleep (default: the service "
                 "external_request_config row).",
        )
        parser.add_argument(
            "--out-root", type=str, default=None,
            help="Override the output root directory.",
        )

    def run(self) -> None:
        from downloads.stock.sse.holders.runner import SseStockHolders

        result = SseStockHolders().run(
            codes=self.args.codes,
            max_codes=self.args.max_codes,
            sleep_sec=self.args.sleep_sec,
            out_root=self.args.out_root,
        )
        logger.info(result)


if __name__ == "__main__":
    SseStockHoldersDownload().execute()
