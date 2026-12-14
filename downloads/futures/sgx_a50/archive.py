"""One-time full-history (2016+) SGX A50 futures archive download
(``downloads_once`` tier).

Daily incremental updates run via ``downloads.futures.sgx_a50``
(``downloads_daily``); this archive module seeds full history once
(Eastmoney → Sina ``CHA50CFD`` failover). Exits cleanly when
``stats.futures_basic_stats`` already carries complete ``CN00Y``
history unless ``--force`` is passed.

Usage:
  python -m downloads.futures.sgx_a50.archive
  python -m downloads.futures.sgx_a50.archive --force
"""
from __future__ import annotations

import argparse
import sys

from _common.db_commons import get_db_connection
from downloads._common import DownloadJob, setup_logger
from downloads.futures.sgx_a50.config import CONTINUOUS_CODE

logger = setup_logger("sgx_a50_archive")

SERVICE = "downloads.futures.sgx_a50.archive"
MIN_ARCHIVE_ROWS = 1500


def _archive_is_complete() -> bool:
    conn = get_db_connection()
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM stats.futures_basic_stats WHERE code = %s",
            (CONTINUOUS_CODE,),
        ).fetchone()
        return bool(row and int(row[0]) >= MIN_ARCHIVE_ROWS)
    finally:
        conn.close()


class SgxA50ArchiveDownload(DownloadJob):
    """One-time full-history archive job for SGX A50 futures."""

    description = ("One-time full-history (2016+) SGX A50 futures archive "
                   "(eastmoney → sina CHA50CFD).")
    component = "sgx_a50_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--force", action="store_true",
                            help="Re-download full archive even when already present")
        parser.add_argument("--sleep", type=float, default=None)
        parser.add_argument("--source", choices=("eastmoney", "sina"), default=None)

    def run(self) -> None:
        if not self.args.force and _archive_is_complete():
            logger.info(
                "[sgx_a50.archive] complete CN00Y archive already present "
                "in stats.futures_basic_stats — marked done (pass --force to re-download)")
            return
        from downloads.futures.sgx_a50.__main__ import SgxA50Download

        argv = ["downloads.futures.sgx_a50", "--full"]
        if self.args.force:
            argv.append("--force")
        if self.args.sleep is not None:
            argv.extend(["--sleep", str(self.args.sleep)])
        if self.args.source:
            argv.extend(["--source", self.args.source])
        saved_argv = sys.argv
        try:
            sys.argv = argv
            SgxA50Download().execute()
        finally:
            sys.argv = saved_argv


if __name__ == "__main__":
    SgxA50ArchiveDownload().execute()
