"""One-time full-history (2020+) US equity index archive download
(``downloads_once`` tier).

Daily incremental updates run via ``downloads.macro.us_index``
(``downloads_daily``); this archive module runs once to seed full
history into ``temps/us_index/sina_{spx,ixic,dji}.csv`` (with automatic
failover to Tencent / Eastmoney). If complete archive CSVs are already
present on disk, exits cleanly without refetching unless ``--force`` is
passed.

Usage:
  python -m downloads.macro.us_index.archive
  python -m downloads.macro.us_index.archive --force
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional

from downloads._common import DownloadJob, resolve_out_dir, setup_logger
from downloads.macro.us_index.__main__ import UsIndexKlinesDownload
from downloads.macro.us_index._endpoints import (
    DEFAULT_START_YEAR,
    INDEX_CODES,
    SOURCE_BY_NAME,
)

logger = setup_logger("macro_us_index_archive")

SERVICE = "downloads.macro.us_index.archive"
MIN_ARCHIVE_ROWS = 1500


def _archive_is_complete(out_dir: Path) -> bool:
    for code in INDEX_CODES:
        code_ok = False
        for src in ("sina", "tencent"):
            p = out_dir / f"{src}_{code.lower()}.csv"
            if p.exists():
                with open(p, "r", encoding="utf-8-sig") as fh:
                    n = sum(1 for _ in fh) - 1
                if n >= MIN_ARCHIVE_ROWS:
                    code_ok = True
                    break
        if not code_ok:
            return False
    return True


class UsIndexArchiveDownload(DownloadJob):
    """One-time full-history archive job for SPX / IXIC / DJI."""

    description = ("One-time full-history (2020+) US equity index archive "
                   "(sina → tencent → eastmoney).")
    component = "macro_us_index_archive"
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
                "[us_index.archive] complete 2020+ archive already present "
                "in %s — marked done (pass --force to re-download)", out_dir)
            return
        UsIndexKlinesDownload().download_us_index_klines(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
            start_year=self.args.start_year,
            source=self.args.source,
            full=True,
        )


if __name__ == "__main__":
    UsIndexArchiveDownload().execute()
