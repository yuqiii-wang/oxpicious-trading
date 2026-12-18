"""builds/options/cffex/__main__.py — Build CFFEX options data and insert to database.

Reads per-day CFFEX options CSV files from:
  - temps/cffex_archive/YYYYMM/YYYYMMDD_options.csv (archive)
  - temps/cffex_options_trend/YYYYMM/YYYYMMDD_options.csv (trend/downloaded)
  - temps/cffex_trend/YYYYMM/YYYYMMDD_options.csv (futures trend, also has options)

Inserts into 7 options tables (same schema as SZSE options):
  - stats.options_identity   (PK: date, contract_code)
  - stats.options_terms      (FK: date, contract_code → identity)
  - stats.options_strike     (FK: date, contract_code → identity)
  - stats.options_settlement (FK: date, contract_code → identity)
  - stats.options_greeks     (FK: date, contract_code → identity)
  - stats.options_volume_oi  (FK: date, contract_code → identity)
  - stats.options_aggregate  (FK: date, contract_code → identity)

Missing-data detection flow:
  1. Glob all *_options.csv files under archive + trend + futures_trend directories
  2. Extract available dates from filenames
  3. Query SELECT DISTINCT date FROM stats.options_identity → existing dates
  4. missing_dates = available_dates - existing_dates
  5. Read ONLY option files whose date is in missing_dates
  6. Parse contracts, compute derived columns (moneyness, ratios, IV, Greeks)
  7. Bulk upsert into 7 options_* tables

With --force: truncate all 7 options_* tables first, so all source dates
are treated as missing.

With --date YYYY-MM-DD: scope the run to that single date and bypass the DB
missing-date skip — the date is always (re)processed and rows already in the
DB are refreshed through the ON CONFLICT upsert write path (no truncation,
no deletes). Mutually exclusive with --force.

With --archive: the archive repair mode (_common.archive_compare) — the
staged cffex_archive/ + cffex_options_trend/ + cffex_trend/ *_options.csv
source-of-record is compared against stats.options_settlement over the
FULL history (not just the newest dates), exchange-scoped, and exactly
the recomputed dates are rebuilt into all 7 tables through the normal
upsert path (the underlying-close refresh rides along — its
underlying_close/moneyness legs are derived and never value-compared).
Mutually exclusive with --force / --date. See the --archive branch in
run() for the per-table comparison mapping.

Usage:
  python -m builds.options.cffex
  python -m builds.options.cffex --start-date 2026-07-01 --end-date 2026-07-31
  python -m builds.options.cffex --force
  python -m builds.options.cffex --code 000300           (single-underlying test filter)
  python -m builds.options.cffex --date 2026-08-28       (force single-date rebuild, no DB skip)
"""
from __future__ import annotations

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST run before the pandas import below (import hook).
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import asyncio
import os
import sys
import time
from datetime import date, datetime
from typing import List, Optional

import pandas as pd

from _common.build_commons import (
    bulk_upsert_async,
    cap_to_closed_sessions,
    find_missing_dates,
    truncate_table_async,
    print_build_header,
    print_wall_time,
    rec_cols,
    TODAY_STR,
    forced_date_scope,
)
from _common.df_utils import epoch_col_to_dt64
from _common.log_setup import setup_logging

from builds.options.cffex.config import (
    PRODUCT_CODES,
    PRODUCT_NAMES,
    PRODUCT_UNDERLYING,
    PRODUCT_TYPES,
)
from builds.options.cffex.paths import (
    CFFEX_ARCHIVE_DIR,
    CFFEX_OPTIONS_TREND_DIR,
    CFFEX_FUTURES_TREND_DIR,
    glob_options_files,
    ymd_from_options_filename,
)
from builds.options.cffex.loader import (
    _read_one_csv,
    build_options_df,
    filter_files_by_dates,
    ymd_to_date,
)

from builds.options.__main__ import OptionsBuild

logger = setup_logging("cffex")

# Underlying index codes for CFFEX options (same as futures mapping)
# IO→000300, HO→000016, MO→000852, CO→000905
_INDEX_UNDERLYING_CODES = [code for code, _ in PRODUCT_UNDERLYING.values()]


def _cffex_archive_source_frame(files, code_filter: str | None = None):
    """Full-history RAW source frame for the --archive comparison.

    The loader's own per-file reader (_read_one_csv — COL_MAP rename,
    empty-contract-code drop) over every discovered *_options.csv, each
    stamped with its filename date, minus the derived legs (contract
    parsing, greeks, ratios — build_options_df recomputes those per
    build date and the comparison never reads them). ``code_filter``
    (bare underlying index code) narrows the frame to that product's
    contracts — the scope composition rule (--code narrows the
    comparison, never the table).

    Returns a frame with (date, exchange, contract_code) +
    prev_settle/close/settle — empty when no file parses.
    """
    import numpy as np
    import pandas as pd

    frames = []
    for filepath in files:
        ymd = ymd_from_options_filename(filepath)
        if not ymd:
            continue
        trade_date = ymd_to_date(ymd)
        if trade_date is None:
            continue
        df = _read_one_csv(filepath)
        if df is None or df.empty:
            continue
        # numpy datetime64[ns] broadcast — the loader's own convention
        df["date"] = np.datetime64(trade_date, "ns")
        frames.append(df)
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames, ignore_index=True)
    if code_filter:
        products = tuple(
            product for product, (code, _name) in PRODUCT_UNDERLYING.items()
            if code == code_filter
        )
        if products:
            out = out[out["contract_code"].str.startswith(products)]
        else:
            out = out.iloc[0:0]
    out["exchange"] = "CFFEX"
    return out


class CffexOptionsBuild(OptionsBuild):
    """``python -m builds.options.cffex`` — CFFEX options ETL → DB.

    Embeddable: builds.options constructs this class with preset args and
    awaits amain() directly (its CFFEX child phase).
    """

    title = "BUILD CFFEX OPTIONS  ·  missing-data-only → DATABASE"
    component = "cffex"

    def add_arguments(self, parser) -> None:
        self.add_date_range_args(parser)
        self.add_code_arg(parser)
        # --archive repair mode (user-directed 2026-12-16) — the usage
        # contract (--archive ⊕ --force/--date) is validated centrally
        # in DataPipeline.parse_argv.
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        # --date / --force are mutually exclusive; parse the forced single date.
        # When set, the date also supersedes any explicit --start/--end range so
        # discovery/loading is scoped to this single day.
        self.forced_date = self.apply_date_force_args()
        if self.forced_date:
            self.args.start_date = self.forced_date.isoformat()
            self.args.end_date = self.forced_date.isoformat()

        # CFFEX option underlyings are bare 6-digit index codes (e.g. 000300) —
        # strip the exchange suffix normalize_code may have appended.
        self.code_filter = self.resolve_code_filter(strip_suffix=True)
        # Set by run()'s normal mode when the underlying-close refresh joined
        # already-built dates — switches the write to the upsert path.
        self._spot_refresh_joined = False

    def header_fields(self) -> dict:
        return {
            "Archive dir":       CFFEX_ARCHIVE_DIR,
            "Options trend dir": CFFEX_OPTIONS_TREND_DIR,
            "Futures trend dir": CFFEX_FUTURES_TREND_DIR,
            "Date range":        f"{self.args.start_date or '(all)'} → {self.args.end_date or '(all)'}",
            "Code filter":       self.code_filter or "(none — all underlyings)",
            "Today":             TODAY_STR,
        }

    async def load_index_ohlcv(
        self,
        conn,
        min_date: date,
        max_date: date,
    ) -> Optional[pd.DataFrame]:
        """Load index close prices from stats.index_basic_stats for moneyness calc.

        Args:
            conn: async database connection
            min_date: earliest date to fetch
            max_date: latest date to fetch

        Returns:
            DataFrame with columns: date, underlying_code, close
        """
        if not _INDEX_UNDERLYING_CODES:
            return None

        try:
            rows = await conn.fetch(
                """
                SELECT extract(epoch from date)::float8 AS date, code, close::float8 AS close
                FROM stats.index_basic_stats
                WHERE code = ANY($1)
                  AND date >= $2
                  AND date <= $3
                ORDER BY date, code
                """,
                _INDEX_UNDERLYING_CODES,
                min_date,
                max_date,
            )

            if not rows:
                return None

            # Whole-column extraction; vectorized conversions — the date
            # column arrives as float8 epoch (extract(epoch) in SQL) and is
            # materialized as datetime64[us] in ONE host pass.
            df = pd.DataFrame(rec_cols(rows))
            df = df.rename(columns={"code": "underlying_code"})
            df["underlying_code"] = df["underlying_code"].astype(str)
            df["close"] = df["close"].astype(float)
            df["date"] = epoch_col_to_dt64(df["date"], index=df.index)
            return df

        except Exception:
            return None

    async def find_missing_cffex_dates(
        self,
        conn,
        source_dates: set[date],
        code_filter: str | None = None,
    ) -> set[date]:
        """Find dates from source_dates that do NOT already have CFFEX options data.

        Scoped to ``exchange = 'CFFEX'`` on the options tables (every options_*
        table carries the venue column) — SZSE/SSE rows never mask CFFEX gaps.

        With code_filter (bare underlying index code), the check is scoped to
        that underlying via stats.options_terms — dates loaded for OTHER
        underlyings no longer mask this underlying's gaps.
        """
        if not source_dates:
            return set()

        if code_filter:
            sql = (
                'SELECT DISTINCT date FROM stats.options_terms '
                "WHERE underlying_code = $1 AND exchange = 'CFFEX'"
            )
            existing_rows = await conn.fetch(sql, code_filter)
        else:
            sql = "SELECT DISTINCT date FROM stats.options_identity WHERE exchange = 'CFFEX'"
            existing_rows = await conn.fetch(sql)
        existing_dates = {r["date"] for r in existing_rows if r["date"] is not None}

        return source_dates - existing_dates

    async def upsert_split_tables_date_mode(self, conn, tables) -> None:
        """Upsert each split table (FK parent first) for --date mode.

        insert_split_tables' plain COPY is conflict-free only because rows are
        PK-checked missing dates upstream; --date mode intentionally re-processes
        rows that may already exist (refresh semantics), so every table is
        written with a bulk ON CONFLICT (date, contract_code) DO UPDATE upsert
        instead — no truncation, no deletes.
        """
        for tbl, rows in tables.items():
            if not rows:
                logger.info(f"    [DB] No rows to upsert into {tbl}")
                continue
            n = await bulk_upsert_async(conn, tbl, rows, key_columns=["date", "contract_code"])
            logger.info(f"    [DB] Upserted {n:,} rows into {tbl}")

    async def _refreshable_zero_spot_dates(self, conn) -> set:
        """Already-built CFFEX dates whose index close is COMPLETE now.

        A date built before ``builds.index`` had that session's close
        carries ``underlying_close = 0`` (the loader's fillna) — moneyness
        0, and every underlying_close-gated consumer (the analysis skew /
        walls / moneyness fetches) skips the date for good, since a built
        date never re-enters the missing-date set (2026-12-14: the 19:01
        Beijing build preceded the nightly index ingest). Candidates =
        the 60 newest built dates holding a zero-spot settlement row
        whose every option underlying HAS a close row now — the
        completeness check keeps a permanently half-fed date from
        re-arming the refresh every run.

        Args:
            conn: async DB connection.
        """
        rows = await conn.fetch(
            """
            WITH cand AS (
                SELECT t.date,
                       count(DISTINCT t.underlying_code) AS n_under
                FROM stats.options_terms t
                JOIN stats.options_settlement s
                  ON s.date = t.date AND s.contract_code = t.contract_code
                WHERE t.exchange = 'CFFEX'
                  AND COALESCE(s.underlying_close, 0) = 0
                GROUP BY t.date
                ORDER BY t.date DESC
                LIMIT 60
            ), closes AS (
                SELECT i.date, count(DISTINCT i.code) AS n_close
                FROM stats.index_basic_stats i
                JOIN cand c ON c.date = i.date
                WHERE i.code = ANY($1)
                GROUP BY i.date
            )
            SELECT c.date
            FROM cand c
            LEFT JOIN closes cl ON cl.date = c.date
            WHERE COALESCE(cl.n_close, 0) >= c.n_under
            """,
            _INDEX_UNDERLYING_CODES,
        )
        return {r["date"] for r in rows}

    async def run(self) -> None:
        from _common.build_commons import (
            get_db_or_exit, truncate_table_async, forced_date_scope,
        )

        args = self.args
        code_filter = self.code_filter
        forced_date = self.forced_date

        if code_filter:
            logger.info(f"    [CODE FILTER] Restricting build to single underlying: {code_filter}")
            if code_filter not in _INDEX_UNDERLYING_CODES:
                logger.info("    [CODE FILTER] Not a CFFEX index underlying — nothing to do for CFFEX; skipping")
                return
        if forced_date:
            logger.info(f"[DATE MODE] Forced single-date build: {forced_date}")

        # ------------------------------------------------------------------
        # 1. Discover source files and available dates
        # ------------------------------------------------------------------
        logger.info("\n[1/4] Discovering source CSV files …")
        all_files = glob_options_files()
        logger.info(f"    → {len(all_files)} *_options.csv files found (archive + options_trend + futures_trend)")

        if not all_files:
            logger.error("    [FATAL] No options CSV files found")
            sys.exit(1)

        # Extract available dates from filenames
        available_dates: set[date] = set()
        for f in all_files:
            ymd = ymd_from_options_filename(f)
            if ymd:
                d = ymd_to_date(ymd)
                if d is not None:
                    available_dates.add(d)

        # Apply date range filter
        if args.start_date:
            start_d = date.fromisoformat(args.start_date)
            available_dates = {d for d in available_dates if d >= start_d}
        if args.end_date:
            end_d = date.fromisoformat(args.end_date)
            available_dates = {d for d in available_dates if d <= end_d}

        # Session-close cap: the daily-stats files fetched before the
        # 15:00 close carry the half-formed session — never load it.
        available_dates = cap_to_closed_sessions(available_dates)

        logger.info(f"    → {len(available_dates)} unique dates available in range")

        # ------------------------------------------------------------------
        # 2. Connect to DB and find missing dates (CFFEX-only)
        # ------------------------------------------------------------------
        logger.info("\n[2/4] Connecting to database and detecting missing dates …")
        conn = await self.connect_db()

        try:
            if args.force:
                if code_filter:
                    # Single-code force mode: delete only this underlying's rows
                    # instead of truncating (FK-safe order handled by the helper).
                    logger.info(f"    [DB] Force mode for underlying {code_filter}: deleting existing rows")
                    from builds.options.tables import delete_underlying_rows_async
                    await delete_underlying_rows_async(conn, code_filter)
                else:
                    logger.info("    [DB] Force mode: truncating existing tables")
                    for tbl in (
                        "stats.options_aggregate",
                        "stats.options_volume_oi",
                        "stats.options_greeks",
                        "stats.options_settlement",
                        "stats.options_strike",
                        "stats.options_terms",
                        "stats.options_identity",
                    ):
                        await truncate_table_async(conn, tbl)
                missing_dates = available_dates
            elif forced_date:
                # --date mode: bypass the DB missing-date skip — the forced date
                # is ALWAYS (re)processed; rows already in the DB are refreshed
                # through the ON CONFLICT upsert path in step 4 (no deletes).
                missing_dates = forced_date_scope(available_dates, forced_date)
            elif self.args.archive:
                # --archive (user-directed 2026-12-16): the FULL
                # source-vs-DB comparison decides the plan over ALL
                # available dates. Source = the staged *_options.csv rows
                # (_cffex_archive_source_frame — archive + options_trend +
                # futures_trend trees); primary comparison target =
                # stats.options_settlement. Per-table mapping of the 7
                # options_* tables (all PK (contract_code, date), each
                # carrying the denormalized exchange):
                #   options_settlement — PRIMARY: keys (date, exchange,
                #     contract_code) = the PK members + venue, value-
                #     compared on the SOURCE-PROVIDED prev_settle/close/
                #     settle only (pct_change is also source-provided but
                #     stored NUMERIC(10,4) while 涨跌2 publishes finer
                #     precision → false divergence; *_norm /
                #     underlying_close / moneyness_ratio are derived);
                #   options_identity / options_terms / options_strike /
                #     options_greeks / options_volume_oi /
                #     options_aggregate — ride the plan's recompute
                #     dates: those dates are rebuilt through the normal
                #     7-table split + upsert, refreshing every table.
                # The underlying-close refresh (zero-spot healing) rides
                # along BELOW: underlying_close/moneyness are derived
                # from stats.index_basic_stats, invisible to the value
                # compare, so a date whose spot landed late is re-included
                # exactly like the normal branch does.
                # db-only rows (stored, no staged record) are reported by
                # the plan, never deleted; archive never purges.
                from _common.archive_compare import (
                    ArchiveComparison,
                    CallableSourceAdapter,
                )

                # scope composition: --start-date/--end-date narrow the
                # comparison to the in-range staged files (available_dates
                # is the range-filtered, session-close-capped date set)
                src_df = _cffex_archive_source_frame(
                    filter_files_by_dates(all_files, available_dates),
                    code_filter)
                if len(src_df) == 0:
                    logger.info("    [INFO] No CFFEX option rows parsed from the staged CSVs — nothing to compare")
                    return
                comparison = ArchiveComparison(
                    source=CallableSourceAdapter(
                        loader=lambda frame=src_df: frame,
                        key_cols=("date", "exchange", "contract_code"),
                        value_cols=("prev_settle", "close", "settle"),
                        label="temps/cffex_* *_options.csv",
                    ),
                    target_table="stats.options_settlement",
                    conn=conn,
                    # 4dp storage vs the publisher's finer precision (see
                    # the pct_change exclusion note above).
                    atol=1e-4,
                    logger=logger,
                )
                plan = await comparison.run()
                missing_dates = set(plan.recompute_dates)
                if not code_filter:
                    refresh_dates = (
                        {d for d in await self._refreshable_zero_spot_dates(conn)
                         if d in available_dates}
                        - missing_dates
                    )
                    if refresh_dates:
                        logger.info(
                            f"    [DB] underlying-close refresh of already-built dates "
                            f"{sorted(refresh_dates)}"
                        )
                        missing_dates |= refresh_dates
            else:
                # With --code, only that underlying's dates are checked (via
                # options_terms) so other underlyings' loaded dates don't mask
                # this underlying's gaps.
                missing_dates = set(await self.find_missing_cffex_dates(conn, available_dates, code_filter=code_filter))
                # Underlying-close refresh: re-include built dates whose spot
                # never landed but whose index close is COMPLETE now — the
                # write below takes the upsert path for them (rows exist).
                refresh_dates = (
                    {d for d in await self._refreshable_zero_spot_dates(conn)
                     if d in available_dates}
                    - missing_dates
                ) if not code_filter else set()
                if refresh_dates:
                    logger.info(
                        f"    [DB] underlying-close refresh of already-built dates "
                        f"{sorted(refresh_dates)}"
                    )
                    missing_dates |= refresh_dates
                self._spot_refresh_joined = bool(refresh_dates)

            logger.info(
                f"    [DB] {len(missing_dates)} dates missing from "
                f"stats.options_identity (out of {len(available_dates)} available)",
            )

            if not missing_dates:
                logger.info(
                    "    [INFO] Database is up to date — no new dates to insert",
                )
                return

            # ------------------------------------------------------------------
            # 3. Read only missing-date source files and build options frame
            # ------------------------------------------------------------------
            logger.info(f"\n[3/4] Reading source CSVs for {len(missing_dates)} missing dates …")
            missing_files = filter_files_by_dates(all_files, missing_dates)
            logger.info(f"    → {len(missing_files)} source CSV files to read")

            if not missing_files:
                logger.info("    [INFO] No source files for missing dates")
                return

            # Load index close prices for moneyness calculation
            missing_min = min(missing_dates)
            missing_max = max(missing_dates)
            index_ohlcv = await self.load_index_ohlcv(conn, missing_min, missing_max)
            if index_ohlcv is not None and len(index_ohlcv) > 0:
                logger.info(f"    [INDEX] Loaded {len(index_ohlcv)} index rows for moneyness")
            else:
                logger.info("    [INDEX] No index data available — moneyness will be 0")

            options_df = build_options_df(missing_files, index_ohlcv)

            # Filter to the target underlying if --code is set — BEFORE the
            # derived columns, whose per-underlying aggregates (volume_pct,
            # total_volume_underlying, …) are computed within one underlying.
            if code_filter and len(options_df) > 0:
                n_before = len(options_df)
                options_df = options_df[
                    options_df["underlying_code"] == code_filter
                ].reset_index(drop=True)
                logger.info(f"    [CODE FILTER] Options rows {n_before:,} → {len(options_df):,} for underlying {code_filter}")

            if len(options_df) == 0:
                logger.info("    [INFO] No options rows parsed from missing-date files")
                return

            logger.info(f"    → {len(options_df):,} options rows  ·  {options_df['underlying_code'].nunique()} underlyings")
            # Host boundary: a host-backed proxy frame still dispatches ops with
            # cudf implementations through the GPU path, so the frame must keep
            # only GPU-convertible dtypes (datetime64 dates, no object columns).
            # Python dates are emitted at the very last extraction step by
            # records_from_frame's numpy M-branch.
            if hasattr(options_df, "to_pandas"):  # GPU frame → host at DB boundary
                options_df = options_df.to_pandas()

            logger.info(f"    → date range: {options_df['date'].min().date()} → {options_df['date'].max().date()}")

            # ------------------------------------------------------------------
            # 4. Insert to database
            # ------------------------------------------------------------------
            logger.info("\n[4/4] Inserting data to database …")

            # Dates stay datetime64 on the frame: a .dt.date object column
            # poisons every later cudf op with MixedTypeError fallbacks. The
            # datetime64 columns are emitted as datetime.date by
            # records_from_frame's numpy M-branch (asyncpg DATE codec).
            options_db = options_df.copy()

            # Dedupe within batch
            options_db = options_db.drop_duplicates(subset=["date", "contract_code"], keep="last")

            # Split into the 7 options_* tables: plain COPY-insert when rows
            # are PK-checked missing dates (conflict-free), ON CONFLICT upsert
            # when rows may already exist (--date mode, or the underlying-close
            # refresh re-processed built dates → refreshed, not duplicated).
            from builds.options.tables import build_split_tables, insert_split_tables

            tables = build_split_tables(
                options_db, underlying_target_type="INDEX", exchange="CFFEX",
            )
            if forced_date or self.args.archive or self._spot_refresh_joined:
                # Refresh over existing rows → ON CONFLICT upsert (plain COPY
                # in insert_split_tables would hit PK conflicts); --archive
                # recomputes divergent keys that already exist — it never
                # purges, everything rest through the upsert
                await self.upsert_split_tables_date_mode(conn, tables)
            else:
                await insert_split_tables(conn, tables)

        finally:
            await conn.close()

        # Console summary
        if not options_df.empty:
            logger.info(f"\n  Underlying distribution:")
            for code, sub in options_df.groupby("underlying_code"):
                name = str(sub["underlying_name"].dropna().iloc[0]) if sub["underlying_name"].notna().any() else ""
                n_dates = int(sub["date"].dt.strftime("%Y-%m-%d").nunique())
                n_contracts = int(sub["contract_code"].nunique())
                n_strikes = int(sub["strike_price"].nunique())
                logger.info(
                    f"    · {code:<8s} {name:<16s} {n_dates:>4d} days  "
                    f"{n_contracts:>4d} contracts  {n_strikes:>3d} strikes",
                )


if __name__ == "__main__":
    CffexOptionsBuild().execute()