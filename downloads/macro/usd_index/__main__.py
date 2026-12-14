"""Download the USD Index (DXY) daily bars — daily incremental mode by
default (1-day / tiny recent-window fetch with automatic failover; full
2020+ archive lives in ``downloads.macro.usd_index.archive`` under
``downloads_once``).

Daily incremental source chain:
  1. ``sina_diniw`` (primary)        — Sina 1-day direct DINIW quote (113 B)
     → cumulative merge into ``temps/us_index/sina_daily_dxy.csv``
  2. ``frankfurter_daily`` (fallback) — Frankfurter 14-day ECB range (~700 B)
     → cumulative merge into ``temps/us_index/frankfurter_daily_dxy.csv``
  3. ``sina_fx6`` (fallback #2)      — Sina 1-day 6-pair FX batch quote (1 KB)
     → cumulative merge into ``temps/us_index/sina_daily_dxy.csv``

Pass ``--full`` (or run ``python -m downloads.macro.usd_index.archive``)
for full 2020+ archive download (``sina → frankfurter → eastmoney``).

Usage:
  python -m downloads.macro.usd_index
  python -m downloads.macro.usd_index --source frankfurter_daily
  python -m downloads.macro.usd_index --full
"""
from __future__ import annotations

import argparse
from typing import Dict, Optional

import pandas as pd

from downloads._common import (
    DownloadJob,
    RunStats,
    build_default_session,
    resolve_out_dir,
    setup_logger,
)
from downloads.macro.us_index._endpoints import merge_rows_into_csv
from downloads.macro.usd_index._endpoints import (
    CSV_COLUMNS,
    DAILY_SOURCE_NAMES,
    DEFAULT_DAILY_DAYS,
    DEFAULT_START_YEAR,
    SOURCE_BY_NAME,
    UsdIndexEndpoints,
)

logger = setup_logger("macro_usd_index")

SERVICE = "downloads.macro.usd_index"

CSV_ENCODING = "utf-8-sig"


class UsdIndexKlinesDownload(DownloadJob):
    """DownloadJob for the USD index daily incremental fetch (with
    ``--full`` archive mode and automatic failover)."""

    description = ("Download the US Dollar Index daily bars (incremental "
                   "sina_diniw → frankfurter_daily → sina_fx6; --full "
                   "for 2020+ archive).")
    component = "macro_usd_index"
    service = SERVICE

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--out-root", type=str, default=None,
                            help="Alternative output root directory")
        parser.add_argument("--sleep-sec", type=float, default=None,
                            help="Sleep seconds between requests "
                                 f"(default: external_request_config JSON for {SERVICE})")
        parser.add_argument("--start-year", type=int,
                            default=DEFAULT_START_YEAR,
                            help=f"First year to keep (default: {DEFAULT_START_YEAR})")
        parser.add_argument("--days", type=int, default=DEFAULT_DAILY_DAYS,
                            help=f"Window days for daily fallback (default: {DEFAULT_DAILY_DAYS})")
        parser.add_argument("--full", action="store_true",
                            help="Run full-history archive mode instead of daily incremental")
        parser.add_argument("--source", type=str, default=None,
                            choices=sorted(set(DAILY_SOURCE_NAMES) | set(SOURCE_BY_NAME)),
                            help="Pin a single source instead of automatic failover")

    def download_usd_index_klines(
        self,
        *,
        out_root: Optional[str] = None,
        sleep_sec: Optional[float] = None,
        start_year: int = DEFAULT_START_YEAR,
        source: Optional[str] = None,
        full: bool = False,
        days: int = DEFAULT_DAILY_DAYS,
    ) -> Dict[str, object]:
        out_dir = resolve_out_dir("", "us_index", out_root)
        session = build_default_session()
        endpoints = UsdIndexEndpoints()
        use_full = full or (source in SOURCE_BY_NAME)
        sources = (
            endpoints.resolve_sources(source)
            if use_full
            else endpoints.resolve_daily_sources(source, days=days)
        )
        proxy = endpoints.build_proxy(SERVICE, sleep_sec)
        stats = RunStats()

        for idx, src in enumerate(sources):
            try:
                rows = src.fetch(
                    session, proxy, start_year, SERVICE, logger=logger,
                )
            except Exception as exc:
                logger.warning(
                    "[DXY] source '%s' raised %s: %s",
                    src.name, type(exc).__name__, exc,
                )
                rows = []

            if rows:
                out_path = out_dir / f"{src.csv_stem}.csv"
                if use_full:
                    frame = pd.DataFrame(rows, columns=CSV_COLUMNS)
                    frame.to_csv(out_path, index=False, encoding=CSV_ENCODING)
                    final_rows = rows
                else:
                    final_rows = merge_rows_into_csv(
                        out_path, rows, CSV_COLUMNS, encoding=CSV_ENCODING)
                stats.downloaded += 1
                stats.files.append(str(out_path))
                logger.info(
                    "[DXY] saved %s via '%s' (+%d fetched, %d total: %s → %s)",
                    out_path.name, src.name, len(rows), len(final_rows),
                    final_rows[0]["date"], final_rows[-1]["date"],
                )
                return stats.to_dict(
                    out_dir=str(out_dir),
                    mode="full" if use_full else "daily",
                    instruments=1,
                    source=src.name,
                )

            if idx + 1 < len(sources):
                nxt = sources[idx + 1].name
                logger.warning(
                    "[DXY] source '%s' failed — switching to fallback '%s'",
                    src.name, nxt,
                )

        logger.warning(
            "[DXY] all sources failed (%s) — no CSV written",
            ", ".join(s.name for s in sources),
        )
        stats.empty += 1
        return stats.to_dict(out_dir=str(out_dir), instruments=0)

    def run(self) -> None:
        self.download_usd_index_klines(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
            start_year=self.args.start_year,
            source=self.args.source,
            full=self.args.full,
            days=self.args.days,
        )


if __name__ == "__main__":
    UsdIndexKlinesDownload().execute()
