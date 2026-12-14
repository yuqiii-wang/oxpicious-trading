"""One-time full-history (2018+) US overnight rates archive download
(``downloads_once`` tier).

Daily incremental updates run via ``downloads.macro.us_short_rate``
(``downloads_daily``); this archive module runs once to seed full
history into ``temps/us_short_rate/`` — ``nyfed_sofr_<year>.csv`` (the
NY Fed SOFR fields) + ``fred_rates_<year>.csv`` (IORB + the SOFR
fallback cells) per year. Exits cleanly when already complete unless
``--force`` is passed.

Usage:
  python -m downloads.macro.us_short_rate.archive
  python -m downloads.macro.us_short_rate.archive --force
"""
from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from downloads._common import DownloadJob, resolve_out_dir, setup_logger
from downloads.macro.us_short_rate.__main__ import UsShortRateDownload
from downloads.macro.us_short_rate._endpoints import DEFAULT_START_YEAR

logger = setup_logger("macro_us_short_rate_archive")

SERVICE = "downloads.macro.us_short_rate.archive"

# A year counts as seeded only when BOTH complementary file families are
# present and non-trivial (the header row alone is ~80 B).
_MIN_FILE_BYTES = 300


def _archive_is_complete(out_dir: Path, start_year: int) -> bool:
    for yr in range(start_year, date.today().year + 1):
        for stem in ("nyfed_sofr", "fred_rates"):
            p = out_dir / f"{stem}_{yr}.csv"
            if not p.exists() or p.stat().st_size < _MIN_FILE_BYTES:
                return False
    return True


class UsShortRateArchiveDownload(DownloadJob):
    """One-time full-history archive job for US overnight rates."""

    description = ("One-time full-history (2018+) US overnight rates "
                   "archive (NY Fed SOFR per-year search spans → FRED "
                   "SOFR/IORB per-year CSVs).")
    component = "macro_us_short_rate_archive"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--force", action="store_true",
                            help="Re-download full archive even when already present")
        parser.add_argument("--out-root", type=str, default=None)
        parser.add_argument("--sleep-sec", type=float, default=None)
        parser.add_argument("--start-year", type=int, default=DEFAULT_START_YEAR)
        parser.add_argument("--source", type=str, default=None,
                            choices=sorted({"nyfed", "fred"}))

    def run(self) -> None:
        out_dir = resolve_out_dir("", "us_short_rate", self.args.out_root)
        if not self.args.force and _archive_is_complete(out_dir, self.args.start_year):
            logger.info(
                "[us_short_rate.archive] complete %d+ archive already present "
                "in %s — marked done (pass --force to re-download)",
                self.args.start_year, out_dir)
            return
        UsShortRateDownload().download_short_rates(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
            start_year=self.args.start_year,
            source=self.args.source,
            full=True,
        )


if __name__ == "__main__":
    UsShortRateArchiveDownload().execute()
