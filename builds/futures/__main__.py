"""builds/futures/__main__.py — Build CFFEX futures baseline data → database.

Reads per-day futures CSV files from temps/cffex_archive/YYYYMM/YYYYMMDD_futures.csv
and inserts into:
  - stats.futures_identity   (PK: date, code)
  - stats.futures_basic_stats (FK: date, code → identity)

Missing-data detection flow:
  1. Glob all *_futures.csv files under CFFEX archive
  2. Extract available dates from filenames
  3. Query stats.futures_identity for existing dates in DB
  4. missing_dates = available_dates - existing_dates
  5. Read ONLY source files whose date is in missing_dates
  6. Parse contract codes → build identity + basic_stats DataFrames
  7. Bulk upsert into stats.futures_identity + stats.futures_basic_stats

With --force: purge this build's CFFEX rows (code-matched) first, so all
source dates are treated as missing — the futures tables are SHARED with
the SGX CN / HKEX MCA offshore families (12_futures.sql), so the purge is
code-scoped, never a TRUNCATE. With --force --code <contract>: only that
contract's rows are deleted instead.

With --date YYYY-MM-DD: build ONLY that single date and bypass the DB
missing-date skip — the date is (re)built even if already present (existing
rows are refreshed through the normal upsert path; no truncation, no
deletes). Mutually exclusive with --force.

With --archive: the archive repair mode (_common.archive_compare) — the
FULL source-vs-DB comparison decides the recompute set instead of the
missing-date scan: every (date, contract) pair missing from
stats.futures_basic_stats anywhere in history plus every shared pair whose
source OHLCV columns diverged from the stored row (beyond the 6-dp
tolerance) is recomputed and upserted; db-only rows are reported, never
deleted. The comparison's source is the loader's own merged output over
ALL files in the window (its filename dates + code normalization ride
along; a second file read is avoided by filtering the built frames to the
plan's pairs). The identity rides the same pairs (FK parent, refreshed
alongside). The CFFEX code scope is preserved (the loader parses only the
registered products); --code narrows the comparison's scope. Mutually
exclusive with --force / --date.

Usage:
  python -m builds.futures
  python -m builds.futures --start-date 2024-01-01 --end-date 2026-07-23
  python -m builds.futures --date 2026-07-23           (force single-date rebuild)
  python -m builds.futures --force
  python -m builds.futures --code IF2609              (single-contract test filter)
  python -m builds.futures --archive                   (archive repair — source-vs-DB comparison)

The :class:`FuturesBuild` entry class (a :class:`DataBuild` subclass)
owns the runtime lifecycle + common argparse. Bootstrap-first layout:
``bootstrap_runtime()`` (pre-check → cudf.pandas hook → UTF-8 stdout)
runs BEFORE the module-level pandas import below; ``execute()`` detects
the completed bootstrap and skips re-running it.
"""
from __future__ import annotations

from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import os
import sys
import time
from datetime import date as _date
from typing import List

import numpy as np
import pandas as pd

from _common.build_commons import (
    cap_to_closed_sessions,
    find_missing_dates,
    forced_date_scope,
    print_build_header,
    print_wall_time,
    TODAY_STR,
)
from builds._commons.code_filter import (
    find_missing_dates_code_aware,
)
from builds._commons.row_emission import records_from_frame
from _common.df_utils import to_py_dates
from _common.log_setup import setup_logging
from _common.db_commons import chunked_purge_async

from builds.futures.paths import CFFEX_ARCHIVE_DIR, CFFEX_TREND_DIR
from builds.futures.loader import (
    glob_futures_files,
    filter_files_by_dates,
    ymd_from_futures_filename,
    ymd_to_date,
    build_futures_df,
)
from builds.futures.config import CFFEX_CODE_SCOPE

from _common.data_build import DataBuild

logger = setup_logging("futures")

# The staged CFFEX csv's own numeric columns (config.COL_MAP's targets —
# the build computes none of them): the --archive value comparison runs
# over these only (user-directed 2026-12-16 — never a derived column).
SOURCE_VALUE_COLS: tuple[str, ...] = (
    "open", "high", "low", "close", "settlement_price", "prev_settlement",
    "change", "change_pct", "trading_shares", "trading_amount",
    "open_interest", "open_interest_change", "delta",
)

class FuturesBuild(DataBuild):
    """``python -m builds.futures`` — CFFEX futures baseline build."""

    title = "BUILD CFFEX FUTURES BASELINE  ·  missing-dates-only → DATABASE"
    component = "futures"

    def add_arguments(self, parser) -> None:
        self.add_date_range_args(parser)
        self.add_code_arg(parser)
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        # --date / --force are mutually exclusive; parse the forced date early.
        forced = self.apply_date_force_args()
        if forced is not None:
            # Single-date scope overrides any explicit --start-date/--end-date.
            self.args.start_date = self.args.end_date = forced.isoformat()
        # CFFEX contract codes (e.g. IF2609) carry no exchange suffix — strip
        # whatever normalize_code may have appended to a bare code.
        self.code_filter = self.resolve_code_filter(strip_suffix=True)

    def header_fields(self) -> dict:
        mode = ("FORCE (purge CFFEX rows + full rebuild)" if self.args.force
                else "archive (full source-vs-DB comparison)"
                if self.args.archive
                else "incremental (missing dates only)")
        return {
            "Mode":             mode,
            "Source dirs": f"{CFFEX_ARCHIVE_DIR} + {CFFEX_TREND_DIR}",
            "Date range":       f"{self.args.start_date or '(all)'} → {self.args.end_date or '(all)'}",
            "Code filter":      self.code_filter or "(none — all contracts)",
            "Today":            TODAY_STR,
        }

    async def run(self) -> None:
        args = self.args
        code_filter = self.code_filter
        forced = self.forced_date

        if code_filter:
            logger.info(f"    [CODE FILTER] Restricting build to single contract: {code_filter}")
        if forced is not None:
            logger.info(f"[DATE MODE] Forced single-date build: {forced}")

        # ------------------------------------------------------------------
        # 1. Discover source files and available dates
        # ------------------------------------------------------------------
        logger.info("\n[1/3] Discovering source CSV files …")
        all_files = sorted(
            glob_futures_files(CFFEX_ARCHIVE_DIR)
            + glob_futures_files(CFFEX_TREND_DIR)
        )
        logger.info(f"    → {len(all_files)} *_futures.csv files available "
              f"(archive + daily trend)")

        if not all_files:
            logger.error("    [FATAL] No futures CSV files found")
            sys.exit(1)

        # Extract available dates from filenames (stdlib date — no proxied
        # Timestamp .date() calls, one PER FILE under cudf.pandas)
        available_dates: set[_date] = set()
        for f in all_files:
            ymd = ymd_from_futures_filename(f)
            if ymd:
                d = ymd_to_date(ymd)
                if d is not None:
                    available_dates.add(d)

        # Apply date range filter
        if args.start_date:
            start_d = pd.to_datetime(args.start_date).date()
            available_dates = {d for d in available_dates if d >= start_d}
        if args.end_date:
            end_d = pd.to_datetime(args.end_date).date()
            available_dates = {d for d in available_dates if d <= end_d}

        # Session-close cap: the daily-stats files fetched before the
        # 15:00 close carry the half-formed session — never load it.
        available_dates = cap_to_closed_sessions(available_dates)

        logger.info(f"    → {len(available_dates)} unique dates available in range")

        # ------------------------------------------------------------------
        # 2. Connect to DB and find missing dates
        # ------------------------------------------------------------------
        logger.info("\n[2/3] Connecting to database and detecting missing dates …")
        conn = await self.connect_db()

        try:
            if forced is not None:
                # --date mode: bypass the DB missing-date skip — the forced date
                # is ALWAYS processed (rows already in the DB are refreshed via
                # the upsert path below; no truncation, no deletes).
                missing_dates = forced_date_scope(available_dates, forced)
            elif args.force:
                if code_filter:
                    # Single-code force mode: delete only this contract's rows
                    # (FK child first, identity last) instead of truncating.
                    logger.info(f"    [DB] Force mode for code {code_filter}: deleting existing rows for this code")
                    await conn.execute(
                        "DELETE FROM stats.futures_basic_stats WHERE code = $1", code_filter
                    )
                    await conn.execute(
                        "DELETE FROM stats.futures_identity WHERE code = $1", code_filter
                    )
                else:
                    logger.info(
                        "    [DB] Force mode: purging CFFEX rows only "
                        "(tables shared with SGX CN / HKEX MCA families)",
                    )
                    # FK order: child (basic_stats) first, identity last;
                    # chunked by the partition key per the bulk-write rule.
                    for table in ("stats.futures_basic_stats",
                                  "stats.futures_identity"):
                        deleted = await chunked_purge_async(
                            conn, table,
                            where_sql="code ~ $1",
                            params=(CFFEX_CODE_SCOPE,),
                        )
                        logger.info(f"    [DB] purged {deleted} rows from {table}")
                missing_dates = available_dates
            elif self.args.archive:
                # --archive: the FULL source-vs-DB comparison decides the
                # recompute pairs (the _common.archive_compare contract) —
                # the loader's merged output over ALL files in the window
                # vs stats.futures_basic_stats keyed (date, code), value
                # columns = the staged csv's own numerics (SOURCE_VALUE_COLS
                # — the build computes none of them); db-only rows are
                # reported by the plan, never deleted. The identity rides
                # the same pairs (FK parent, refreshed alongside). --code
                # narrows the comparison's scope (scope_values); the CFFEX
                # code scope is preserved by the loader's own parse gate
                # (only registered products survive parse_contract_code).
                from _common.archive_compare import (
                    ArchiveComparison,
                    CallableSourceAdapter,
                )

                logger.info(
                    "\n    [ARCHIVE] reading the FULL source for the "
                    "source-vs-DB comparison …",
                )
                # The window narrows the comparison like any scope: read
                # every file of the windowed + session-capped date set
                # (the --start/--end range applied above), never all_files.
                archive_files = filter_files_by_dates(all_files, available_dates)
                identity_df, basic_df = build_futures_df(archive_files, verbose=True)
                if basic_df.empty:
                    logger.info("    [INFO] No futures rows parsed from the source — nothing to compare")
                    return
                comparison = ArchiveComparison(
                    source=CallableSourceAdapter(
                        loader=lambda f=basic_df: f,
                        key_cols=("date", "code"),
                        value_cols=list(SOURCE_VALUE_COLS),
                        label="temps/cffex_archive + temps/cffex_trend",
                    ),
                    target_table="stats.futures_basic_stats",
                    conn=conn,
                    scope_values=[code_filter] if code_filter else None,
                    # NUMERIC(10,4)/4dp storage vs the publisher's finer
                    # precision (the options children exclude pct_change
                    # for the same reason) — 4dp tolerance, else every
                    # finer-precision row is permanently divergent.
                    atol=1e-4,
                    logger=logger,
                )
                plan = await comparison.run()
                if plan.is_noop:
                    logger.info("    [INFO] Database matches the archive — no futures rows to compute")
                    return
                # The exact recompute set (missing ∪ divergent): both frames
                # filtered to the plan's pairs — no second file read.
                basic_df = comparison.filter_recompute(basic_df)
                identity_df = comparison.filter_recompute(identity_df)
                logger.info(
                    f"    [DB] {len(basic_df):,} (date, code) pairs in the archive "
                    f"recompute set (missing {plan.n_missing:,} + divergent "
                    f"{plan.n_divergent:,}; db-only {plan.n_db_only:,} reported)",
                )
                missing_dates = None  # the frames carry the plan's pairs already
            elif code_filter:
                # Single-code mode: only check this contract's dates so dates
                # loaded for OTHER contracts don't mask this code's gaps.
                missing_dates = await find_missing_dates_code_aware(
                    conn, "stats.futures_identity", available_dates, code_filter
                )
            else:
                # Scope to this build's CFFEX contracts: the identity table
                # is SHARED with the offshore CN (SGX) / MCA (HKEX) A50
                # families, whose daily rows would otherwise make every
                # date look present and silently skip the CFFEX CSVs
                # (2026-08..2026-11 basis gap — same masking the exchange=
                # guard prevents for multi-exchange identity tables).
                missing_dates = await find_missing_dates(
                    conn, "stats.futures_identity", available_dates,
                    code_scope=CFFEX_CODE_SCOPE,
                )

            if missing_dates is None:
                # --archive: identity_df/basic_df above ARE the exact
                # recompute set (the frames filtered to the plan's pairs) —
                # nothing to re-plan or re-read here.
                pass
            else:
                logger.info(
                    f"    [DB] {len(missing_dates)} dates missing from "
                    f"stats.futures_identity (out of {len(available_dates)} available)",
                )

                if not missing_dates:
                    logger.info(
                        "    [INFO] Database is up to date — no new futures dates to insert",
                    )
                    return

                # --------------------------------------------------------------
                # 3. Filter to missing-date files and build rows
                # --------------------------------------------------------------
                logger.info(
                    f"\n[3/3] Reading source CSVs for {len(missing_dates)} missing dates …",
                )
                missing_files = filter_files_by_dates(all_files, missing_dates)
                logger.info(f"    → {len(missing_files)} source CSV files to read")

                if not missing_files:
                    logger.info("    [INFO] No source files for missing dates")
                    return

                identity_df, basic_df = build_futures_df(missing_files, verbose=True)

                # Filter to the target contract if --code is set (boolean-mask
                # results are fresh frames; DB emission is index-blind — no reindex)
                if code_filter:
                    if len(identity_df) > 0:
                        n_before = len(identity_df)
                        identity_df = identity_df[identity_df["code"] == code_filter]
                        logger.info(f"    [CODE FILTER] Identity rows {n_before:,} → {len(identity_df):,} for code {code_filter}")
                    if len(basic_df) > 0:
                        n_before = len(basic_df)
                        basic_df = basic_df[basic_df["code"] == code_filter]
                        logger.info(f"    [CODE FILTER] Basic-stats rows {n_before:,} → {len(basic_df):,} for code {code_filter}")

            if identity_df.empty or basic_df.empty:
                logger.info("    [INFO] No futures rows parsed from missing-date files")
                return

            n_codes = identity_df["code"].nunique()
            d0 = identity_df["date"].min()
            d1 = identity_df["date"].max()
            logger.info(
                f"    → {len(identity_df):,} identity rows · {n_codes} contracts",
            )
            logger.info(f"    → date range: {d0} → {d1}")

            # ------------------------------------------------------------------
            # 4. Insert to database
            # ------------------------------------------------------------------
            logger.info("\n[DB] Inserting data …")

            # Dedupe on the datetime64 date column first (native hash ops;
            # drop_duplicates on the object-date column logs a
            # MixedTypeError per call), then convert dates to datetime.date
            # for asyncpg at this boundary — ONE host numpy pass per column
            # (a cudf-backed .dt.date falls back per element).
            identity_db = identity_df.copy()
            identity_db = identity_db.drop_duplicates(
                subset=["date", "code"], keep="last"
            )
            to_py_dates(identity_db, ["date"])

            basic_db = basic_df.copy()
            basic_db = basic_db.drop_duplicates(
                subset=["date", "code"], keep="last"
            )
            to_py_dates(basic_db, ["date"])

            # Build row dicts for bulk upsert (zip-based assembly, no
            # to_dict("records") — cudf.pandas falls back once per row)
            identity_rows: List[dict] = records_from_frame(
                identity_db, np.asarray(identity_db.columns).tolist())
            basic_rows: List[dict] = records_from_frame(
                basic_db, np.asarray(basic_db.columns).tolist())

            pk_cols = ["date", "code"]

            # Insert identity first (FK parent)
            if identity_rows:
                n_copied, n_upserted = await self._copy_or_upsert(
                    conn, "stats.futures_identity", identity_rows, pk_cols
                )
            else:
                logger.info(
                    "    [DB] No new identity rows to insert into stats.futures_identity",
                )

            # Insert basic_stats
            if basic_rows:
                n_copied, n_upserted = await self._copy_or_upsert(
                    conn, "stats.futures_basic_stats", basic_rows, pk_cols
                )
            else:
                logger.info(
                    "    [DB] No new basic_stats rows to insert into stats.futures_basic_stats",
                )

        finally:
            await conn.close()

        # Console summary
        if not identity_df.empty:
            logger.info(f"\n  Product distribution:")
            for product_code, sub in identity_df.groupby("product_code"):
                n_dates = int(sub["date"].nunique())
                n_contracts = int(sub["code"].nunique())
                logger.info(
                    f"    · {product_code:<4s} "
                    f"{sub['name'].iloc[0]:<20s} "
                    f"{n_dates:>4d} days  {n_contracts:>3d} contracts",
                )

    @staticmethod
    async def _copy_or_upsert(conn, table: str, rows: List[dict], pk_cols: List[str]):
        """COPY-then-upsert split write with the standard inserted log line."""
        from _common.build_commons import copy_or_upsert_split_async

        n_copied, n_upserted = await copy_or_upsert_split_async(
            conn, table, rows, pk_cols
        )
        total = n_copied + n_upserted
        via = "COPY" if n_copied > 0 and n_upserted == 0 else \
              f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
              "upsert"
        logger.info(
            f"    [DB] Inserted {total:,} rows into {table} via {via}",
        )
        return n_copied, n_upserted


if __name__ == "__main__":
    FuturesBuild().execute()
