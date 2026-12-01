"""builds.us_macro.pipeline — Build the US macro family (US Treasury
yield curve + US equity indices) and upsert to the database.

Reads the CSVs written by the two separate download tasks and upserts
the three US macro tables:

  1. stats.us_macro_identity — one identity row per US business day
     (the UNION of the treasury and index dates)
  2. stats.us_treasury       — daily par yield curve, wide: the 13
     published tenor columns + the market-standard term spreads
  3. stats.us_index          — daily OHLC + change + volume per index

Computed HERE (the sources carry neither — the UI stays a pure data
surface):
  - term_spread_2s10s = us_10y − us_2y, term_spread_3m10s = us_10y −
    us_3m (percentage points; NaN where either tenor is unpublished)
  - change / change_pct per index code over the full history (close vs
    the previous trading-day close, via the shared grouped_shift
    helper)

Missing-data detection flow (DB-first, date-grain — the identity is
date-keyed like debt_calendar, so the whole family shares one date
diff):
  1. Read the treasury year-CSVs + the per-index CSVs (full history —
     the downloaders rewrite them each run)
  2. Compute the term spreads + per-code change columns
  3. Query stats.us_macro_identity for existing dates
  4. missing_dates = available_dates − existing_dates
  5. If none: exit early (DB is up to date)
  6. Emit rows (ONE host unwrap at the boundary) filtered to the
     missing dates; identity first, then the two satellites

With --force: truncate all three tables first (children before the
identity parent — FK), so all source rows are treated as missing.

With --date YYYY-MM-DD: build ONLY that single date and bypass the DB
missing-date skip — the date is (re)built even if already present
(existing rows refresh through the normal upsert path). Mutually
exclusive with --force.

Usage:
  python -m builds.us_macro
  python -m builds.us_macro --date 2026-11-27
  python -m builds.us_macro --force

Prerequisites:
  Run `python -m downloads.macro.ustreasury` and
  `python -m downloads.macro.us_index` first to (re)generate the
  temps/us_treasury/*.csv + temps/us_index/*.csv source files.

Dataframe note: small frames (≤ ~2k rows/source, the sanctioned
small-CSV host route) — the only frame ops are the typed concat, the
grouped_shift for prev_close and column arithmetic; the ONE host
unwrap happens at the row-emission boundary (`_host` + the
row_emission helpers).
"""
from __future__ import annotations

import argparse
import logging
import os
import time

import pandas as pd

from builds._commons.row_emission import dates_as_date_list, records_from_frame


def _host(df):
    """Unwrap a cudf-backed frame to host pandas ONCE before row emission
    (records_from_frame / dates_as_date_list). Frames stay cudf-dispatched
    through all processing — host conversion happens only at this final
    boundary."""
    return df.to_pandas() if hasattr(df, "to_pandas") else df

from _common.build_commons import (
    add_common_build_args,
    enforce_date_force_exclusion,
    forced_date_scope,
    copy_or_upsert_split_async,
    get_db_or_exit,
    parse_date_arg,
    print_build_header,
    print_wall_time,
    truncate_table_async,
)
from _common.df_utils import grouped_shift

from builds.us_macro.paths import (
    INDEX_CODES,
    INDEX_CSVS,
    TREASURY_YEAR_CSVS,
    US_INDEX_DIR,
    US_TREASURY_DIR,
)

logger = logging.getLogger(__name__)

# The treasury CSV column order (downloads.macro.ustreasury CSV_COLUMNS).
TENOR_COLS = ["us_1m", "us_2m", "us_3m", "us_4m", "us_6m", "us_1y",
              "us_2y", "us_3y", "us_5y", "us_7y", "us_10y", "us_20y",
              "us_30y"]
SPREAD_COLS = ["term_spread_2s10s", "term_spread_3m10s"]
TREASURY_COLS = ["date", *TENOR_COLS, *SPREAD_COLS]
INDEX_COLS = ["date", "code", "open", "high", "low", "close",
              "change", "change_pct", "volume"]
IDENTITY_COLS = ["date"]


class UsMacroPipeline:
    """Argv-scoped US macro build (the MacroPipeline shape: ``__init__``
    parses sys.argv — the UsMacroBuild delegate passes no namespace — and
    ``run()`` holds the flow)."""

    def __init__(self, args: argparse.Namespace | None = None) -> None:
        if args is None:
            ap = argparse.ArgumentParser()
            add_common_build_args(ap)
            args = ap.parse_args()
        self.args: argparse.Namespace = args

    async def insert_rows(self, conn, table: str, rows, pk_cols: list) -> None:
        """COPY/upsert rows into table and print the outcome line."""
        n_copied, n_upserted = await copy_or_upsert_split_async(conn, table, rows, pk_cols)
        total = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info(f"    [DB] Inserted {total:,} rows into {table} via {via}")

    # ------------------------------------------------------------------
    # Frame building (cudf-dispatched)
    # ------------------------------------------------------------------
    def load_treasury_frame(self) -> pd.DataFrame | None:
        """Read the per-year treasury CSVs into one typed frame.

        The CSVs are our downloader's output (clean ISO dates, header
        ``date,us_1m,…,us_30y``); read via the sanctioned small-CSV
        route and typed explicitly (dates datetime64 via format-parse,
        tenors float64, unpublished tenor cells → NaN). The term-spread
        columns are computed HERE — tenor arithmetic, NaN where either
        leg is unpublished.
        """
        if not TREASURY_YEAR_CSVS:
            logger.error(f"    [FATAL] no treasury year-CSVs under {US_TREASURY_DIR}")
            return None
        frames = []
        for csv_path in TREASURY_YEAR_CSVS:
            df = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig")
            if df is not None and len(df) > 0:
                frames.append(df)
        if not frames:
            logger.error("    [FATAL] all treasury year-CSVs empty")
            return None
        df = pd.concat(frames, ignore_index=True)
        df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
        for col in TENOR_COLS:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        df["term_spread_2s10s"] = df["us_10y"] - df["us_2y"]
        df["term_spread_3m10s"] = df["us_10y"] - df["us_3m"]
        return df.sort_values("date").drop_duplicates("date", keep="last") \
                 .reset_index(drop=True)

    def load_index_frame(self) -> pd.DataFrame | None:
        """All indices' rows in ONE frame + per-code change columns
        (computed over the FULL history — the shift needs the previous
        trading day even when only the newest rows are missing)."""
        frames = []
        for code in INDEX_CODES:
            csv_path = INDEX_CSVS[code]
            if not os.path.exists(csv_path):
                logger.error(f"    [FATAL] missing source CSV for {code}: {csv_path}")
                return None
            df = pd.read_csv(csv_path, dtype=str, encoding="utf-8-sig")
            if df is None or len(df) == 0:
                logger.warning(f"    [{code}] empty source CSV {csv_path}")
                return None
            df["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")
            for col in ("open", "high", "low", "close", "volume"):
                df[col] = pd.to_numeric(df[col], errors="coerce")
            df["code"] = code
            frames.append(df)
        df = pd.concat(frames, ignore_index=True)
        df = df.sort_values(["code", "date"]).reset_index(drop=True)
        grouped_shift(df, "code", "close", "prev_close", periods=1)
        df["change"] = df["close"] - df["prev_close"]
        df["change_pct"] = (df["close"] / df["prev_close"] - 1.0) * 100.0
        return df

    # ------------------------------------------------------------------
    # Main flow
    # ------------------------------------------------------------------
    async def run(self) -> None:
        # --date / --force are mutually exclusive; parse the forced date early.
        enforce_date_force_exclusion(self.args)
        forced = parse_date_arg(self.args.date)

        t0 = time.time()
        print_build_header(
            "BUILD US MACRO DAILY (UST CURVE + US INDICES)  ·  missing-dates-only → DATABASE",
            **{
                "Treasury dir": US_TREASURY_DIR,
                "Index dir": US_INDEX_DIR,
                "Index codes": ", ".join(INDEX_CODES),
            },
        )

        # ------------------------------------------------------------------
        # (1) Read the source CSVs + compute the spread/change columns
        # ------------------------------------------------------------------
        logger.info("\n[1/4] Reading source CSVs (full history per source) …")
        treasury = self.load_treasury_frame()
        index_df = self.load_index_frame()
        if treasury is None and index_df is None:
            raise SystemExit(1)

        # ------------------------------------------------------------------
        # (2) Missing-date discovery (identity is date-keyed)
        # ------------------------------------------------------------------
        logger.info("\n[2/4] Discovering missing dates …")
        available_dates: set = set()
        if treasury is not None:
            available_dates |= set(dates_as_date_list(_host(treasury["date"])))
        if index_df is not None:
            available_dates |= set(dates_as_date_list(_host(index_df["date"])))
        logger.info(f"    {len(available_dates):,} dates available from the sources")

        conn = await get_db_or_exit()
        if forced is not None:
            # --date mode: bypass the DB missing-date skip — the forced date
            # is ALWAYS processed (existing rows refresh via the upsert path).
            scoped_dates = forced_date_scope(available_dates, forced, "temps/us_* CSVs")
            existing_dates: set = set()
            missing_dates = scoped_dates
        elif self.args.force:
            # --force: purge the scope first (children before the identity
            # parent — FK), so all source rows are treated as missing.
            logger.info("    [FORCE] truncating stats.us_index + stats.us_treasury + stats.us_macro_identity")
            await truncate_table_async(conn, "stats.us_index")
            await truncate_table_async(conn, "stats.us_treasury")
            await truncate_table_async(conn, "stats.us_macro_identity")
            existing_dates = set()
            missing_dates = available_dates
        else:
            existing_rows = await conn.fetch(
                "SELECT date FROM stats.us_macro_identity")
            existing_dates = {r["date"] for r in existing_rows}
            missing_dates = available_dates - existing_dates
        logger.info(f"    [DB] {len(missing_dates):,} dates missing from "
                    f"stats.us_macro_identity ({len(existing_dates):,} present)")

        if not missing_dates:
            logger.info("    [INFO] Database is up to date — no new US macro rows to insert")
            print_wall_time(t0)
            return

        # ------------------------------------------------------------------
        # (3) Emit rows filtered to the missing dates
        # ------------------------------------------------------------------
        logger.info("\n[3/4] Emitting rows (missing dates only) …")
        identity_rows = [{"date": d} for d in sorted(missing_dates)]
        treasury_rows: list = []
        if treasury is not None:
            host_treasury = _host(treasury)
            all_treasury_rows = records_from_frame(host_treasury, TREASURY_COLS)
            treasury_rows = [r for r in all_treasury_rows
                             if r["date"] in missing_dates]
        index_rows: list = []
        if index_df is not None:
            host_index = _host(index_df)
            all_index_rows = records_from_frame(host_index, INDEX_COLS)
            index_rows = [r for r in all_index_rows
                          if r["date"] in missing_dates]
        logger.info(f"    {len(identity_rows):,} identity rows, "
                    f"{len(treasury_rows):,} treasury rows, "
                    f"{len(index_rows):,} index rows")

        # ------------------------------------------------------------------
        # (4) Insert (identity first — the satellites FK it)
        # ------------------------------------------------------------------
        logger.info("\n[4/4] Inserting to database (identity → treasury + index) …")
        await self.insert_rows(conn, "stats.us_macro_identity", identity_rows,
                               ["date"])
        if treasury_rows:
            await self.insert_rows(conn, "stats.us_treasury", treasury_rows,
                                   ["date"])
        if index_rows:
            await self.insert_rows(conn, "stats.us_index", index_rows,
                                   ["code", "date"])

        print_wall_time(t0)
