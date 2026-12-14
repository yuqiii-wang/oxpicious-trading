"""Download the US Treasury daily par yield curve — daily incremental
mode by default (1 tiny GET with automatic failover; full 2020+ archive
lives in ``downloads.macro.ustreasury.archive`` under ``downloads_once``).

Daily incremental source chain:
  1. ``treasury_cur_month`` (primary) — home.treasury.gov current-month
     CSV (1 GET, ~500 B, all 13 tenors) → cumulative merge into
     ``temps/us_treasury/daily_yields_<year>.csv``
  2. ``eastmoney_daily`` (fallback #1) — datacenter-web.eastmoney.com
     RPTA_WEB_TREASURYYIELD pageSize=15 (~2 KB, 2Y/5Y/10Y/30Y) →
     ``temps/us_treasury/eastmoney_daily_yields_<year>.csv``
  3. ``fred_daily`` (fallback #2) — FRED DGS* last 20 days →
     ``temps/us_treasury/fred_daily_yields_<year>.csv``

Pass ``--full`` (or run ``python -m downloads.macro.ustreasury.archive``)
for full 2020+ archive download.

Usage:
  python -m downloads.macro.ustreasury
  python -m downloads.macro.ustreasury --source eastmoney_daily
  python -m downloads.macro.ustreasury --full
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
from downloads.macro.ustreasury._endpoints import (
    CSV_COLUMNS,
    DAILY_SOURCE_BY_NAME,
    DEFAULT_START_YEAR,
    SOURCE_BY_NAME,
    UsTreasuryEndpoints,
)

logger = setup_logger("macro_us_treasury")

SERVICE = "downloads.macro.ustreasury"

CSV_ENCODING = "utf-8-sig"


class UsTreasuryYieldsDownload(DownloadJob):
    """DownloadJob for the US Treasury yield curve daily incremental fetch
    (with ``--full`` archive mode and multi-source failover)."""

    description = ("Download US Treasury daily par yields (incremental "
                   "treasury_cur_month → eastmoney_daily → fred_daily; "
                   "--full for 2020+ archive).")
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
                            help=f"First year to fetch in --full mode (default: {DEFAULT_START_YEAR})")
        parser.add_argument("--full", action="store_true",
                            help="Run full-history archive mode instead of daily incremental")
        parser.add_argument("--source", type=str, default=None,
                            choices=sorted(set(DAILY_SOURCE_BY_NAME) | set(SOURCE_BY_NAME)),
                            help="Pin a single source instead of automatic failover")

    def download_treasury_yields(
        self,
        *,
        out_root: Optional[str] = None,
        sleep_sec: Optional[float] = None,
        start_year: int = DEFAULT_START_YEAR,
        source: Optional[str] = None,
        full: bool = False,
    ) -> Dict[str, object]:
        out_dir = resolve_out_dir("", "us_treasury", out_root)
        session = build_default_session()
        endpoints = UsTreasuryEndpoints()
        use_full = full or (source in SOURCE_BY_NAME)
        proxy = endpoints.build_proxy(SERVICE, sleep_sec)
        stats = RunStats()

        if not use_full:
            sources = endpoints.resolve_daily_sources(source)
            cur_year = date.today().year
            for idx, src in enumerate(sources):
                try:
                    by_year = src.fetch_years(
                        session, proxy, [cur_year], SERVICE, logger=logger,
                    )
                except Exception as exc:
                    logger.warning(
                        "[treasury-daily] source '%s' raised %s: %s",
                        src.name, type(exc).__name__, exc,
                    )
                    by_year = {}
                if by_year:
                    for yr, rows in sorted(by_year.items()):
                        if not rows:
                            continue
                        out_path = out_dir / src.csv_filename(yr)
                        final_rows = merge_rows_into_csv(
                            out_path, rows, CSV_COLUMNS, encoding=CSV_ENCODING)
                        stats.downloaded += 1
                        stats.files.append(str(out_path))
                        logger.info(
                            "[treasury %d] saved %s via '%s' (+%d fetched, %d total: %s → %s)",
                            yr, out_path.name, src.name, len(rows),
                            len(final_rows), final_rows[0]["date"],
                            final_rows[-1]["date"],
                        )
                    return stats.to_dict(
                        out_dir=str(out_dir),
                        mode="daily",
                        source=src.name,
                        years=len(by_year),
                    )
                if idx + 1 < len(sources):
                    nxt = sources[idx + 1].name
                    logger.warning(
                        "[treasury-daily] source '%s' failed — switching to fallback '%s'",
                        src.name, nxt,
                    )
            stats.empty += 1
            logger.warning("[us_treasury] all daily sources failed")
            return stats.to_dict(out_dir=str(out_dir), mode="daily", years=0)

        # Full archive mode (per-year failover)
        sources = endpoints.resolve_sources(source)
        remaining_years: List[int] = list(range(start_year, date.today().year + 1))
        total_years = len(remaining_years)
        used_sources: Dict[int, str] = {}

        for idx, src in enumerate(sources):
            if not remaining_years:
                break
            try:
                by_year = src.fetch_years(
                    session, proxy, remaining_years, SERVICE, logger=logger,
                )
            except Exception as exc:
                logger.warning(
                    "[treasury] source '%s' raised %s: %s",
                    src.name, type(exc).__name__, exc,
                )
                by_year = {}

            still_missing: List[int] = []
            for year in remaining_years:
                rows = by_year.get(year) or []
                if not rows:
                    still_missing.append(year)
                    continue
                out_path = out_dir / src.csv_filename(year)
                frame = pd.DataFrame(rows, columns=CSV_COLUMNS)
                frame.to_csv(out_path, index=False, encoding=CSV_ENCODING)
                stats.downloaded += 1
                stats.files.append(str(out_path))
                used_sources[year] = src.name
                logger.info(
                    "[treasury %d] saved %s via '%s' (%d rows, %s → %s)",
                    year, out_path.name, src.name, len(rows),
                    rows[0]["date"], rows[-1]["date"],
                )

            if still_missing and idx + 1 < len(sources):
                nxt = sources[idx + 1].name
                logger.warning(
                    "[treasury] years %s failed on '%s' — switching to fallback '%s'",
                    still_missing, src.name, nxt,
                )
            remaining_years = still_missing

        if remaining_years:
            stats.empty += len(remaining_years)
            logger.warning(
                "[us_treasury] %d year(s) produced no rows across all sources: %s",
                len(remaining_years), remaining_years,
            )
        return stats.to_dict(
            out_dir=str(out_dir),
            mode="full",
            years=total_years - len(remaining_years),
            sources=used_sources,
        )

    def run(self) -> None:
        self.download_treasury_yields(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
            start_year=self.args.start_year,
            source=self.args.source,
            full=self.args.full,
        )


if __name__ == "__main__":
    UsTreasuryYieldsDownload().execute()
