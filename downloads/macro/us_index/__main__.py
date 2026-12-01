"""Download the US equity index daily bars — the stats.us_index data
source (one data, one source task: the three carried indices come only
from the eastmoney push2his kline API).

Source (FULL history per index, ONE GET per index-year window):

  eastmoney global-index daily klines
  (push2his.eastmoney.com /api/qt/stock/kline/get, no auth):
    100.SPX → SPX  (标普500, S&P 500)
    100.NDX → IXIC (纳斯达克, NASDAQ COMPOSITE — the composite, NOT the
             NDX 100)
    100.DJIA → DJI (道琼斯, Dow Jones Industrial Average)
  OHLC + composite volume as published. Russell 2000 is NOT on the
  eastmoney global board (full fs=m:100 list probed 2026-11-28) and no
  other host is reachable from this deployment — RUT is deferred, the
  schema accepts it when a source appears.

Each run overwrites one full-history CSV per index in ``temps/us_index/``
(year windows are merged per code; re-runs simply refresh the files;
the incremental/--force semantics live in the ``builds.us_macro``
upsert):

  eastmoney_spx.csv  eastmoney_ixic.csv  eastmoney_dji.csv

CSV schema (``date, open, high, low, close, volume`` — one row per
trading day, ascending, dates ISO ``YYYY-MM-DD``). change/change_pct
are NOT stored here — they are computed in ``builds.us_macro``.

Anti-bot pacing: the service's external_request_config row sets the
base sleep (5 s, ~21 year-requests per run) through the shared
AntiBotProxy.

The entry point is the :class:`UsIndexKlinesDownload` DownloadJob.

Usage:
  python -m downloads.macro.us_index
  python -m downloads.macro.us_index --start-year 2020
  python -m downloads.macro.us_index --sleep-sec 10 --out-root /tmp/alt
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
from downloads.macro.us_index._endpoints import (
    CSV_COLUMNS,
    DEFAULT_START_YEAR,
    EASTMONEY_SYMBOLS,
    UsIndexEndpoints,
    kline_payload_to_csv_rows,
)

logger = setup_logger("macro_us_index")

SERVICE = "downloads.macro.us_index"

CSV_ENCODING = "utf-8-sig"


class UsIndexKlinesDownload(DownloadJob):
    """DownloadJob for the US index kline fetch cycle — one full-history
    GET per index-year over eastmoney; pacing / out_root stay per-call
    arguments."""

    description = ("Download US equity index daily klines (eastmoney "
                   "push2his: S&P 500 / NASDAQ Composite / Dow Jones, "
                   "full history per index).")
    component = "macro_us_index"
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

    def download_us_index_klines(
        self,
        *,
        out_root: Optional[str] = None,
        sleep_sec: Optional[float] = None,
        start_year: int = DEFAULT_START_YEAR,
    ) -> Dict[str, object]:
        out_dir = resolve_out_dir("", "us_index", out_root)
        session = build_default_session()
        endpoints = UsIndexEndpoints()
        proxy = endpoints.build_proxy(SERVICE, sleep_sec)
        stats = RunStats()

        current_year = date.today().year
        years: List[int] = list(range(start_year, current_year + 1))
        for job in EASTMONEY_SYMBOLS:
            code, secid, stem = job["code"], job["secid"], job["csv_stem"]
            merged: Dict[str, Dict[str, object]] = {}
            for year in years:
                payload = endpoints.fetch_year_klines(
                    session, proxy, secid, year, SERVICE, logger=logger)
                for row in (kline_payload_to_csv_rows(payload)
                            if payload else []):
                    merged[row["date"]] = row
            rows = [merged[d] for d in sorted(merged)]
            if not rows:
                logger.warning("[%s] no rows parsed — %s not written",
                               code, stem)
                stats.empty += 1
                continue

            out_path = out_dir / f"{stem}.csv"
            frame = pd.DataFrame(rows, columns=CSV_COLUMNS)
            frame.to_csv(out_path, index=False, encoding=CSV_ENCODING)
            stats.downloaded += 1
            stats.files.append(str(out_path))
            logger.info("[%s] saved %s (%d rows, %s → %s)", code,
                        out_path.name, len(rows), rows[0]["date"],
                        rows[-1]["date"])

        if stats.empty:
            logger.warning("[us_index] %d index(es) produced no rows",
                           stats.empty)
        return stats.to_dict(out_dir=str(out_dir),
                             instruments=len(EASTMONEY_SYMBOLS)
                             - stats.empty)

    def run(self) -> None:
        self.download_us_index_klines(
            out_root=self.args.out_root,
            sleep_sec=self.args.sleep_sec,
            start_year=self.args.start_year,
        )


if __name__ == "__main__":
    UsIndexKlinesDownload().execute()
