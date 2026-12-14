"""One-time full-depth CDS index archive download (``downloads_once`` tier).

Backfills the whole published history of the five CFETS-SHCH CDS indexes
(2025-12-03 anchor → the latest session) into
temps/chinamoney/cds/cds_his_<slug>_<YYYYMM01>_<YYYYMMLAST>.json + CSV
siblings — the same month-chunk files the daily incremental
(``downloads.bond.cds``, ``downloads_daily``) keeps warm. The CDSIndexHis
endpoint serves one index over at most one calendar month per request, so
the walk is per index × month, paged at 50 rows.

Exits cleanly when the archive is already complete (every index's held
dates cover the debt family calendar through the newest session the
source may have published) unless ``--force`` is passed — a --force
re-walk re-fetches every month chunk by overwrite (the temps-backfill
repair path for a corrupted/superseded file).

Usage:
  python -m downloads.bond.cds.archive
  python -m downloads.bond.cds.archive --force
"""
from __future__ import annotations


import argparse
from datetime import date
from pathlib import Path

from downloads._common import DownloadJob, resolve_out_dir, setup_logger
from downloads.bond.cds.__main__ import (
    CDS_ANCHOR_START,
    CDS_INDEXES,
    CdsDownload,
    _cds_coverage,
)

logger = setup_logger("cds_archive_download")

SERVICE = "downloads.bond.cds.archive"


def _archive_is_complete(out_dir: Path) -> bool:
    """Every index's chunk CSVs hold every weekday session of the debt
    family calendar from its OWN launch floor onward, through the newest
    session the source may have published (the same launch-aware content
    gate the daily cycle uses — complete there means complete here)."""
    for slug in CDS_INDEXES:
        coverage = _cds_coverage(
            out_dir, slug, db_table="stats.debt_calendar",
            window_start=date.fromisoformat(CDS_ANCHOR_START))
        if not coverage.is_complete:
            logger.info(
                "[cds.archive] %s incomplete: %s",
                slug, coverage.summary())
            return False
    return True


class CdsArchiveDownload(DownloadJob):
    """One-time full-depth archive job for the ChinaMoney CDS index family."""

    description = ("One-time full-depth CDS index archive (CFETS-SHCH CDS指数, "
                   "2025-12-03 anchor) — five indexes x month chunks via the paged "
                   "CDSIndexHis endpoint; the daily incremental runs via "
                   "downloads.bond.cds.")
    component = "cds_archive_download"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--force", action="store_true",
                            help="Re-download the full archive even when already complete")
        parser.add_argument("--start-date", default=CDS_ANCHOR_START,
                            help="window start (default: the family's launch-day anchor)")
        parser.add_argument("--end-date", default=None,
                            help="window end (default: today)")
        parser.add_argument("--out-root", type=str, default=None)
        parser.add_argument("--sleep-sec", type=float, default=None)

    def run(self) -> None:
        args = self.args
        out_dir = resolve_out_dir("", "chinamoney/cds", args.out_root if args else None)
        if not args.force and _archive_is_complete(out_dir):
            logger.info(
                "[cds.archive] complete %s+ archive already present in %s — "
                "marked done (pass --force to re-download)",
                CDS_ANCHOR_START, out_dir)
            return
        CdsDownload().download_cds_index(
            out_root=args.out_root if args else None,
            start_date=args.start_date if args else CDS_ANCHOR_START,
            end_date=args.end_date if args else None,
            fetch_all=True,
            sleep_sec=args.sleep_sec if args else None,
        )


if __name__ == "__main__":
    CdsArchiveDownload().execute()
