"""One-time full-history (2020+) US Dollar Index (DXY) archive download
(``downloads_once`` tier).

Daily incremental updates run via ``downloads.macro.usd_index``
(``downloads_daily``); this archive module runs once to seed full
history into ``temps/us_index/sina_dxy.csv`` (with automatic failover
to Frankfurter / Eastmoney). Exits cleanly when already complete unless
``--force`` is passed.

Usage:
  python -m downloads.macro.usd_index.archive
  python -m downloads.macro.usd_index.archive --force
"""
from __future__ import annotations

import argparse
from pathlib import Path

from downloads._common import DownloadJob, resolve_out_dir, setup_logger
from downloads.macro.usd_index.__main__ import UsdIndexKlinesDownload
from downloads.macro.usd_index._endpoints import (
    DEFAULT_START_YEAR,
    SOURCE_BY_NAME,
)

logger = setup_logger("macro_usd_index_archive")

SERVICE = "downloads.macro.usd_index.archive"
MIN_ARCHIVE_ROWS = 1500


def _archive_is_complete(out_dir: Path) -> bool:
    for stem in ("sina_dxy", "frankfurter_dxy"):
        p = out_dir / f"{stem}.csv"
        if p.exists():
            with open(p, "r", encoding="utf-8-sig") as fh:
                n = sum(1 for _ in fh) - 1
            if n >= MIN_ARCHIVE_ROWS:
                return True
    return False


class UsdIndexArchiveDownload(DownloadJob):
    """One-time full-history archive job for DXY."""

    description = ("One-time full-history (2020+) US Dollar Index archive "
                   "(sina 6-pair ICE → frankfurter → eastmoney).")
    component = "macro_usd_index_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--force", action="store_true",
                            help="Re-download full archive even when already present")
        parser.add_argument("--out-root", type=str, default=None)
        parser.add_argument("--sleep-sec", type=float, default=None)
        parser.add_argument("--start-year", type=int, default=DEFAULT_START_YEAR)
        parser.add_argument("--source", type=str, default=None,
                            choices=sorted(SOURCE_BY_NAME))

    def run(self) -> None:
        out_dir = resolve_out_dir("", "us_index", self.args.out_root)
        if not self.args.force and _archive_is_complete(out_dir):
            logger.info(
                "[usd_index.archive] complete 2020+ archive already present "
                "in %s — marked done (pass --force to re-download)", out_dir)
            return
        UsdIndexKlinesDownload().download_usd_index_klines(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
            start_year=self.args.start_year,
            source=self.args.source,
            full=True,
        )


if __name__ == "__main__":
    UsdIndexArchiveDownload().execute()
