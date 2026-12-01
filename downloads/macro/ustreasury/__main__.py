"""Download the US Treasury daily par yield curve — the stats.us_treasury
data source (one data, one source task: the curve comes only from
home.treasury.gov).

Source (FULL history per year, ONE GET per year):

  US Treasury daily par yield curve CSVs
  (home.treasury.gov /resource-center/data-chart-center/interest-rates/
  daily-treasury-rates.csv/{year}/all?type=daily_treasury_yield_curve
  &field_tdr_date_value={year}&page&_format=csv — no auth): all 13
  published tenors (1 Mo … 30 Yr) as par yields in %, one row per US
  banking day. Empty cells = the tenor was not published that day
  (4 Mo only from 2022-10).

Each run overwrites one CSV per year in ``temps/us_treasury/`` (re-runs
simply refresh the files; the incremental/--force semantics live in the
``builds.us_macro`` upsert):

  yields_2020.csv  yields_2021.csv … yields_<current-year>.csv

CSV schema (``date, us_1m, us_2m, us_3m, us_4m, us_6m, us_1y, us_2y,
us_3y, us_5y, us_7y, us_10y, us_20y, us_30y`` — one row per banking
day, ascending, dates ISO ``YYYY-MM-DD``; blank cells stay empty for
the unpublished tenors). The term spreads are NOT stored here — they
are computed in ``builds.us_macro`` from the tenor columns.

Anti-bot pacing: the service's external_request_config row sets the
base sleep (10 s — a .gov host, ~7 year-requests per run) through the
shared AntiBotProxy.

The entry point is the :class:`UsTreasuryYieldsDownload` DownloadJob.

Usage:
  python -m downloads.macro.ustreasury
  python -m downloads.macro.ustreasury --start-year 2020
  python -m downloads.macro.ustreasury --sleep-sec 5 --out-root /tmp/alt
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
from downloads.macro.ustreasury._endpoints import (
    CSV_COLUMNS,
    DEFAULT_START_YEAR,
    UsTreasuryEndpoints,
    yields_csv_to_rows,
)

logger = setup_logger("macro_us_treasury")

SERVICE = "downloads.macro.ustreasury"

CSV_ENCODING = "utf-8-sig"


class UsTreasuryYieldsDownload(DownloadJob):
    """DownloadJob for the treasury-curve fetch cycle — one full-history
    GET per year over home.treasury.gov; pacing / out_root stay per-call
    arguments."""

    description = ("Download the US Treasury daily par yield curve CSVs "
                   "per year (home.treasury.gov, 13 tenors, full "
                   "history per year).")
    component = "macro_us_treasury"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--out-root", type=str, default=None,
                            help="Alternative output root directory")
        parser.add_argument("--sleep-sec", type=float, default=None,
                            help="Sleep seconds between requests "
                                 f"(default: external_request_config JSON for {SERVICE})")
        parser.add_argument("--start-year", type=int,
                            default=DEFAULT_START_YEAR,
                            help=f"First year to fetch (default: {DEFAULT_START_YEAR})")

    def download_treasury_yields(
        self,
        *,
        out_root: Optional[str] = None,
        sleep_sec: Optional[float] = None,
        start_year: int = DEFAULT_START_YEAR,
    ) -> Dict[str, object]:
        out_dir = resolve_out_dir("", "us_treasury", out_root)
        session = build_default_session()
        endpoints = UsTreasuryEndpoints()
        proxy = endpoints.build_proxy(SERVICE, sleep_sec)
        stats = RunStats()

        years: List[int] = list(range(start_year, date.today().year + 1))
        for year in years:
            text = endpoints.fetch_year_yields(
                session, proxy, year, SERVICE, logger=logger)
            rows = yields_csv_to_rows(text) if text else []
            if not rows:
                logger.warning("[treasury %d] no rows parsed — "
                               "not written", year)
                stats.empty += 1
                continue

            out_path = out_dir / f"yields_{year}.csv"
            frame = pd.DataFrame(rows, columns=CSV_COLUMNS)
            frame.to_csv(out_path, index=False, encoding=CSV_ENCODING)
            stats.downloaded += 1
            stats.files.append(str(out_path))
            logger.info("[treasury %d] saved %s (%d rows, %s → %s)",
                        year, out_path.name, len(rows),
                        rows[0]["date"], rows[-1]["date"])

        if stats.empty:
            logger.warning("[us_treasury] %d year(s) produced no rows",
                           stats.empty)
        return stats.to_dict(out_dir=str(out_dir),
                             years=len(years) - stats.empty)

    def run(self) -> None:
        self.download_treasury_yields(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
            start_year=self.args.start_year,
        )


if __name__ == "__main__":
    UsTreasuryYieldsDownload().execute()
