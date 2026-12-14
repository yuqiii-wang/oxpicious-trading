"""One-time full-history (2020+) US Treasury yield curve archive download
(``downloads_once`` tier).

Daily incremental updates run via ``downloads.macro.ustreasury``
(``downloads_daily``); this archive module runs once to seed full
history into ``temps/us_treasury/yields_<year>.csv`` (with failover to
Eastmoney datacenter / FRED). Exits cleanly when already complete unless
``--force`` is passed.

Usage:
  python -m downloads.macro.ustreasury.archive
  python -m downloads.macro.ustreasury.archive --force
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from downloads._common import DownloadJob, resolve_out_dir, setup_logger
from downloads.macro.ustreasury.__main__ import UsTreasuryYieldsDownload
from downloads.macro.ustreasury._endpoints import (
    DEFAULT_START_YEAR,
    SOURCE_BY_NAME,
)

logger = setup_logger("macro_us_treasury_archive")

SERVICE = "downloads.macro.ustreasury.archive"


def _archive_is_complete(out_dir: Path, start_year: int) -> bool:
    for yr in range(start_year, date.today().year + 1):
        p = out_dir / f"yields_{yr}.csv"
        if not p.exists() or p.stat().st_size < 500:
            return False
    return True


class UsTreasuryArchiveDownload(DownloadJob):
    """One-time full-history archive job for US Treasury yields."""

    description = ("One-time full-history (2020+) US Treasury yield curve "
                   "archive (home.treasury.gov → eastmoney_datacenter → fred).")
    component = "macro_us_treasury_archive"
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
        out_dir = resolve_out_dir("", "us_treasury", self.args.out_root)
        if not self.args.force and _archive_is_complete(out_dir, self.args.start_year):
            logger.info(
                "[ustreasury.archive] complete %d+ archive already present "
                "in %s — marked done (pass --force to re-download)",
                self.args.start_year, out_dir)
            return
        UsTreasuryYieldsDownload().download_treasury_yields(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
            start_year=self.args.start_year,
            source=self.args.source,
            full=True,
        )


if __name__ == "__main__":
    UsTreasuryArchiveDownload().execute()
