"""Download the US overnight rates (SOFR + IORB) — daily incremental
mode by default (2 tiny GETs; full-history archive lives in
``downloads.macro.us_short_rate.archive`` under ``downloads_once``).

Unlike the treasury curve's substitutable failover chain, the two daily
sources are COMPLEMENTARY — the run fetches BOTH every night:

  1. ``nyfed_daily`` — NY Fed ``last/30.json`` (~30 latest SOFR reference
     rates: rate + percentiles + volume) → cumulative merge into
     ``temps/us_short_rate/nyfed_daily_sofr_<year>.csv``
  2. ``fred_daily`` — FRED SOFR + IORB 20-day tails →
     ``temps/us_short_rate/fred_daily_rates_<year>.csv``
     (the ONLY keyless IORB carrier; also the SOFR failover — when the
     NY Fed leg fails, fred's SOFR cell still fills the headline rate
     through the build's per-cell priority merge, only the percentiles /
     volume degrade)

Pass ``--full`` (or run ``python -m downloads.macro.us_short_rate.archive``)
for the full-history archive download.

Usage:
  python -m downloads.macro.us_short_rate
  python -m downloads.macro.us_short_rate --source fred_daily
  python -m downloads.macro.us_short_rate --full
"""
from __future__ import annotations

import argparse
from datetime import date
from typing import Dict, List, Optional

import pandas as pd

from downloads._common import (
    DownloadJob,
    RunStats,
    build_default_session,
    resolve_out_dir,
    setup_logger,
)
from downloads.macro.us_index._endpoints import merge_rows_into_csv
from downloads.macro.us_short_rate._endpoints import (
    CSV_COLUMNS,
    DAILY_SOURCE_BY_NAME,
    DEFAULT_START_YEAR,
    SOURCE_BY_NAME,
    UsShortRateEndpoints,
)

logger = setup_logger("macro_us_short_rate")

SERVICE = "downloads.macro.us_short_rate"

CSV_ENCODING = "utf-8-sig"


class UsShortRateDownload(DownloadJob):
    """DownloadJob for the US overnight rates (SOFR + IORB) fetch — daily
    incremental complementary pair (with ``--full`` archive mode)."""

    description = ("Download US overnight rates SOFR + IORB (daily: "
                   "nyfed last/30 + fred 20d tails; --full for the "
                   "2018+ archive).")
    component = "macro_us_short_rate"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--out-root", type=str, default=None,
                            help="Alternative output root directory")
        parser.add_argument("--sleep-sec", type=float, default=None,
                            help="Sleep seconds between requests "
                                 f"(default: external_request_config JSON for {SERVICE})")
        parser.add_argument("--start-year", type=int,
                            default=DEFAULT_START_YEAR,
                            help=f"First year to fetch in --full mode (default: {DEFAULT_START_YEAR})")
        parser.add_argument("--full", action="store_true",
                            help="Run full-history archive mode instead of daily incremental")
        parser.add_argument("--source", type=str, default=None,
                            choices=sorted(set(DAILY_SOURCE_BY_NAME) | set(SOURCE_BY_NAME)),
                            help="Pin a single source instead of the complementary pair")

    def download_short_rates(
        self,
        *,
        out_root: Optional[str] = None,
        sleep_sec: Optional[float] = None,
        start_year: int = DEFAULT_START_YEAR,
        source: Optional[str] = None,
        full: bool = False,
    ) -> Dict[str, object]:
        out_dir = resolve_out_dir("", "us_short_rate", out_root)
        session = build_default_session()
        endpoints = UsShortRateEndpoints()
        use_full = full or (source in SOURCE_BY_NAME)
        proxy = endpoints.build_proxy(SERVICE, sleep_sec)
        stats = RunStats()

        if not use_full:
            # Daily incremental: run the COMPLEMENTARY pair — every source
            # merges its own rows into its own cumulative CSV (a failed
            # source degrades only its columns; it never blocks the other).
            sources = endpoints.resolve_daily_sources(source)
            cur_year = date.today().year
            fetched_years = 0
            for src in sources:
                try:
                    by_year = src.fetch_years(
                        session, proxy, [cur_year], SERVICE, logger=logger,
                    )
                except Exception as exc:
                    logger.warning(
                        "[short-rate-daily] source '%s' raised %s: %s",
                        src.name, type(exc).__name__, exc,
                    )
                    by_year = {}
                for yr, rows in sorted(by_year.items()):
                    if not rows:
                        continue
                    out_path = out_dir / src.csv_filename(yr)
                    final_rows = merge_rows_into_csv(
                        out_path, rows, CSV_COLUMNS, encoding=CSV_ENCODING)
                    stats.downloaded += 1
                    stats.files.append(str(out_path))
                    fetched_years += 1
                    logger.info(
                        "[short-rate %d] saved %s via '%s' (+%d fetched, %d total: %s → %s)",
                        yr, out_path.name, src.name, len(rows),
                        len(final_rows), final_rows[0]["date"],
                        final_rows[-1]["date"],
                    )
            if not stats.files:
                stats.empty += 1
                logger.warning("[us_short_rate] all daily sources failed")
            return stats.to_dict(
                out_dir=str(out_dir),
                mode="daily",
                years=fetched_years,
            )

        # Full archive mode (per-year walk per source — the sources are
        # complementary, so every source walks EVERY year; nyfed seeds the
        # SOFR fields, fred seeds IORB + the SOFR fallback cells).
        sources = endpoints.resolve_sources(source)
        years: List[int] = list(range(start_year, date.today().year + 1))
        used_sources: Dict[int, str] = {}

        for src in sources:
            try:
                by_year = src.fetch_years(
                    session, proxy, years, SERVICE, logger=logger,
                )
            except Exception as exc:
                logger.warning(
                    "[short-rate] source '%s' raised %s: %s",
                    src.name, type(exc).__name__, exc,
                )
                by_year = {}
            for yr in years:
                rows = by_year.get(yr) or []
                if not rows:
                    continue
                out_path = out_dir / src.csv_filename(yr)
                frame = pd.DataFrame(rows, columns=CSV_COLUMNS)
                frame.to_csv(out_path, index=False, encoding=CSV_ENCODING)
                stats.downloaded += 1
                stats.files.append(str(out_path))
                used_sources.setdefault(yr, src.name)
                logger.info(
                    "[short-rate %d] saved %s via '%s' (%d rows, %s → %s)",
                    yr, out_path.name, src.name, len(rows),
                    rows[0]["date"], rows[-1]["date"],
                )

        if not stats.files:
            stats.empty += len(years)
            logger.warning(
                "[us_short_rate] no year produced rows across all sources: %s",
                years,
            )
        return stats.to_dict(
            out_dir=str(out_dir),
            mode="full",
            years=len(used_sources),
            sources=used_sources,
        )

    def run(self) -> None:
        self.download_short_rates(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
            start_year=self.args.start_year,
            source=self.args.source,
            full=self.args.full,
        )


if __name__ == "__main__":
    UsShortRateDownload().execute()
