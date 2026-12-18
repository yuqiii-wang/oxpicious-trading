"""builds.us_macro.pipeline — Build the US macro family (US Treasury
yield curve + US equity indices + US overnight rates) and upsert to the
database.

Reads the CSVs written by the separate download tasks and upserts the
four US macro tables:

  1. stats.us_macro_identity — one identity row per US business day
     (the UNION of the treasury, index and short-rate dates)
  2. stats.us_treasury       — daily par yield curve, wide: the 13
     published tenor columns + the market-standard term spreads
  3. stats.us_index          — daily OHLC + change + volume per index
  4. stats.us_short_rate     — daily SOFR (rate + percentiles + volume)
     + IORB + the derived SOFR−IORB spread

Computed HERE (the sources carry neither — the UI stays a pure data
surface):
  - term_spread_2s10s = us_10y − us_2y, term_spread_3m10s = us_10y −
    us_3m (percentage points; NaN where either tenor is unpublished)
  - change / change_pct per index code over the full history (close vs
    the previous trading-day close, via the shared grouped_shift
    helper)
  - sofr_iorb_spread = sofr − iorb (percentage points; NaN before
    IORB's 2021-07-29 inception)

Missing-data detection flow (DB-first, date-grain — the identity is
date-keyed like debt_calendar, so the whole family shares one date
diff; the index satellite is per-(code, date)):
  1. Read the treasury year-CSVs + the per-index CSVs + the short-rate
     year-CSVs (full history — the downloaders rewrite them each run)
  2. Compute the term spreads + per-code change columns + the SOFR−IORB
     spread
  3. Query the identity / treasury / index / short_rate tables for
     existing keys
  4. missing_keys = available_keys − existing_keys (per table)
  5. refresh pairs/dates = each index's newest existing date still
     present in the fresh CSVs + the short-rate table's newest existing
     date — re-upserted every run. Index: the DXY row comes from the
     sina forex quote, an IN-TRADE intraday snapshot at download time
     (16:00 CST). Short rate: IORB is known AHEAD (FRED carries the
     announced value before the session) while SOFR publishes ~08:00 ET
     the NEXT business day — the frontier date can land IORB-only and
     its SOFR arrives the following run (treasury rows arrive settled —
     no refresh)
  6. If neither: exit early (DB is up to date)
  7. Emit rows (ONE host unwrap at the boundary) filtered to the
     missing keys + refresh pairs/dates; identity first, then the three
     satellites

With --force: truncate all four tables first (children before the
identity parent — FK), so all source rows are treated as missing.

With --date YYYY-MM-DD: build ONLY that single date and bypass the DB
missing-date skip — the date is (re)built even if already present (existing
rows refresh through the normal upsert path). Mutually exclusive with
--force.

With --archive: the archive repair mode (_common.archive_compare) — the
three satellites' FULL source-vs-DB comparisons decide the plan instead of
the missing-key diff: every key missing from a table anywhere in history
plus every shared key whose source value columns diverged from the stored
row (beyond the 6-dp tolerance — e.g. a settled-over intraday freeze) is
recomputed and upserted; db-only rows are reported, never deleted. Value
columns are the sources' own (the treasury tenor yields, the index OHLCV,
the SOFR/IORB series) — never a derived column (the term spreads, the
per-code change fields, the SOFR−IORB spread — a recompute regenerates
those). The newest-row refresh is subsumed (a settled-over freeze shows up
as divergence once the CSVs carry the settled values). The identity is a
value-less date table — its archive plan IS the missing-date diff.
Mutually exclusive with --force / --date.

Usage:
  python -m builds.us_macro
  python -m builds.us_macro --date 2026-11-27
  python -m builds.us_macro --force
  python -m builds.us_macro --archive

Prerequisites:
  Run `python -m downloads.macro.ustreasury`,
  `python -m downloads.macro.us_index` and
  `python -m downloads.macro.us_short_rate` first to (re)generate the
  temps/us_treasury/*.csv + temps/us_index/*.csv +
  temps/us_short_rate/*.csv source files.

Dataframe note: small frames (≤ ~2k rows/source, the sanctioned
small-CSV host route) — the only frame ops are the typed concat, the
grouped_shift for prev_close and column arithmetic; the ONE host
unwrap happens at the row-emission boundary (`_host` + the
row_emission helpers).
"""
from __future__ import annotations

import argparse
import datetime
import logging
import time

import pandas as pd

from builds._commons.row_emission import records_from_frame


def _host(df):
    """Unwrap a cudf-backed frame to host pandas ONCE before row emission
    (records_from_frame). Frames stay cudf-dispatched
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

from builds.us_macro.csv_converter import (
    IndexCsvConverter,
    SHORT_RATE_COLS,
    TENOR_COLS,
    TreasuryCsvConverter,
    ShortRateCsvConverter,
)
from builds.us_macro.paths import (
    INDEX_CODES,
    US_INDEX_DIR,
    US_SHORT_RATE_DIR,
    US_TREASURY_DIR,
    discover_index_csvs,
    discover_short_rate_csvs,
    discover_treasury_csvs,
)

logger = logging.getLogger(__name__)

SPREAD_COLS = ["term_spread_2s10s", "term_spread_3m10s"]
TREASURY_COLS = ["date", *TENOR_COLS, *SPREAD_COLS]
INDEX_COLS = ["date", "code", "open", "high", "low", "close",
              "change", "change_pct", "volume"]
IDENTITY_COLS = ["date"]
SHORT_RATE_FRAME_COLS = ["date", *SHORT_RATE_COLS, "sofr_iorb_spread"]


class UsMacroPipeline:
    """Argv-scoped US macro build (the MacroPipeline shape: ``__init__``
    parses sys.argv — the UsMacroBuild delegate passes no namespace — and
    ``run()`` holds the flow)."""

    def __init__(self, args: argparse.Namespace | None = None) -> None:
        if args is None:
            ap = argparse.ArgumentParser()
            add_common_build_args(ap)
            # --archive (the repair run mode) lives on the INNER parser —
            # the UsMacroBuild delegate parses leniently
            # (allow_unknown_args); its usage contract is validated here,
            # right after the parse.
            from _common.archive_compare import add_archive_arg

            add_archive_arg(ap)
            args = ap.parse_args()
            from _common.archive_compare import validate_archive_mode

            validate_archive_mode(args)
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
    # Frame building (multi-source CSV normalization + priority merge)
    # ------------------------------------------------------------------
    def load_treasury_frame(self) -> pd.DataFrame | None:
        """Read all staged treasury source CSVs (home.treasury.gov + FRED
        fallbacks) into one normalized frame, merging per date by priority."""
        src_files = discover_treasury_csvs(US_TREASURY_DIR)
        if not src_files:
            logger.error(f"    [FATAL] no treasury CSVs under {US_TREASURY_DIR}")
            return None
        df = TreasuryCsvConverter().load_and_merge(src_files)
        if df is None:
            logger.error("    [FATAL] all treasury source CSVs empty/unusable")
        return df

    def load_index_frame(self) -> pd.DataFrame | None:
        """Read all staged source CSVs per index code (sina / tencent /
        frankfurter / eastmoney), merge by priority, and compute per-code
        change / change_pct over the full history."""
        sources_by_code = discover_index_csvs(US_INDEX_DIR)
        return IndexCsvConverter().load_and_merge(sources_by_code)

    def load_short_rate_frame(self) -> pd.DataFrame | None:
        """Read all staged overnight-rate CSVs (NY Fed SOFR / FRED
        SOFR+IORB), merge per cell by priority, and compute the
        SOFR−IORB spread. Returns None (never fatal) when no short-rate
        CSVs exist yet — a downloader outage must not fail the whole
        family build."""
        src_files = discover_short_rate_csvs(US_SHORT_RATE_DIR)
        if not src_files:
            logger.warning(
                "    [WARN] no short-rate CSVs under %s — "
                "stats.us_short_rate skipped this run", US_SHORT_RATE_DIR)
            return None
        return ShortRateCsvConverter().load_and_merge(src_files)

    # ------------------------------------------------------------------
    # --archive comparisons (user-directed 2026-12-16)
    # ------------------------------------------------------------------
    @staticmethod
    async def _archive_comparison(conn, frame, table: str, key_cols: tuple,
                                  value_cols: tuple, label: str):
        """One satellite's archive comparison — the converter's merged
        frame vs the table over the FULL history (the CallableSourceAdapter
        contract: the priority-merge semantics ride along). A None frame
        yields an empty plan. The comparison logs its own plan summary;
        the caller reads the recompute set off the returned comparison."""
        from _common.archive_compare import ArchiveComparison, CallableSourceAdapter

        src = _host(frame) if frame is not None else None
        comparison = ArchiveComparison(
            source=CallableSourceAdapter(
                loader=lambda f=src: f,
                key_cols=key_cols,
                value_cols=value_cols,
                label=label,
            ),
            target_table=table,
            conn=conn,
            logger=logger,
        )
        await comparison.run()
        return comparison

    # ------------------------------------------------------------------
    # Main flow
    # ------------------------------------------------------------------
    async def run(self) -> None:
        # --date / --force are mutually exclusive; parse the forced date early.
        enforce_date_force_exclusion(self.args)
        forced = parse_date_arg(self.args.date)

        t0 = time.time()
        print_build_header(
            "BUILD US MACRO DAILY (UST CURVE + US INDICES + SHORT RATES)  ·  missing-keys + newest-row-refresh → DATABASE",
            **{
                "Treasury dir": US_TREASURY_DIR,
                "Index dir": US_INDEX_DIR,
                "Short-rate dir": US_SHORT_RATE_DIR,
                "Index codes": ", ".join(INDEX_CODES),
            },
        )

        # ------------------------------------------------------------------
        # (1) Read the source CSVs + compute the spread/change columns
        # ------------------------------------------------------------------
        logger.info("\n[1/4] Reading source CSVs (full history per source) …")
        treasury = self.load_treasury_frame()
        index_df = self.load_index_frame()
        short_rate = self.load_short_rate_frame()
        if treasury is None and index_df is None:
            raise SystemExit(1)

        # ------------------------------------------------------------------
        # (2) Missing-key discovery (per-table PK: identity date, treasury
        #     date, and per-code (code, date) for stats.us_index so staggered
        #     arrivals or per-code holes are never masked by identity dates)
        # ------------------------------------------------------------------
        logger.info("\n[2/4] Discovering missing keys …")
        all_treasury_rows: list = (
            records_from_frame(_host(treasury), TREASURY_COLS)
            if treasury is not None else []
        )
        all_index_rows: list = (
            records_from_frame(_host(index_df), INDEX_COLS)
            if index_df is not None else []
        )
        all_short_rate_rows: list = (
            records_from_frame(_host(short_rate), SHORT_RATE_FRAME_COLS)
            if short_rate is not None else []
        )
        available_treasury_dates: set = {r["date"] for r in all_treasury_rows}
        available_index_pairs: set = {(r["code"], r["date"]) for r in all_index_rows}
        available_short_rate_dates: set = {r["date"] for r in all_short_rate_rows}
        available_dates: set = (
            available_treasury_dates
            | {d for _, d in available_index_pairs}
            | available_short_rate_dates
        )
        logger.info(
            f"    {len(available_dates):,} dates available "
            f"({len(available_treasury_dates):,} treasury, "
            f"{len(available_index_pairs):,} index code-dates, "
            f"{len(available_short_rate_dates):,} short-rate)"
        )

        conn = await get_db_or_exit()
        refresh_index_pairs: set = set()
        refresh_short_rate_dates: set = set()
        if forced is not None:
            # --date mode: bypass the DB missing-key skip — the forced date
            # is ALWAYS processed (existing rows refresh via the upsert path).
            scoped_dates = forced_date_scope(available_dates, forced, "temps/us_* CSVs")
            missing_identity_dates = scoped_dates
            missing_treasury_dates = scoped_dates & available_treasury_dates
            missing_index_pairs = {
                pair for pair in available_index_pairs if pair[1] in scoped_dates
            }
            missing_short_rate_dates = scoped_dates & available_short_rate_dates
        elif self.args.force:
            # --force: purge the scope first (children before the identity
            # parent — FK), so all source rows are treated as missing.
            logger.info("    [FORCE] truncating stats.us_short_rate + stats.us_index "
                        "+ stats.us_treasury + stats.us_macro_identity")
            await truncate_table_async(conn, "stats.us_short_rate")
            await truncate_table_async(conn, "stats.us_index")
            await truncate_table_async(conn, "stats.us_treasury")
            await truncate_table_async(conn, "stats.us_macro_identity")
            missing_identity_dates = available_dates
            missing_treasury_dates = available_treasury_dates
            missing_index_pairs = available_index_pairs
            missing_short_rate_dates = available_short_rate_dates
        elif self.args.archive:
            # --archive: the satellites' FULL source-vs-DB comparisons
            # decide the plan (the _common.archive_compare contract) —
            # every key missing anywhere in history plus every shared key
            # whose source value columns diverged; db-only rows are
            # reported by each plan, never deleted. The refresh windows
            # are subsumed (a settled-over freeze shows up as divergence
            # once the CSVs carry the settled values — see the module
            # docstring); the identity is a value-less date table, so its
            # archive plan is the plain missing-date diff.
            existing_identity_dates = {
                r["date"] for r in await conn.fetch(
                    "SELECT date FROM stats.us_macro_identity")
            }
            missing_identity_dates = available_dates - existing_identity_dates
            treasury_cmp = await self._archive_comparison(
                conn, treasury, "stats.us_treasury", ("date",), TENOR_COLS,
                "temps/us_treasury CSVs")
            missing_treasury_dates = set(treasury_cmp.plan.recompute_dates)
            index_cmp = await self._archive_comparison(
                conn, index_df, "stats.us_index", ("date", "code"),
                ("open", "high", "low", "close", "volume"),
                "temps/us_index CSVs")
            missing_index_pairs = {
                (code, d)
                for code, dates in index_cmp.missing_dates_by_scope().items()
                for d in dates
            }
            short_rate_cmp = await self._archive_comparison(
                conn, short_rate, "stats.us_short_rate", ("date",),
                SHORT_RATE_COLS, "temps/us_short_rate CSVs")
            missing_short_rate_dates = set(short_rate_cmp.plan.recompute_dates)
        else:
            existing_identity_dates = {
                r["date"] for r in await conn.fetch("SELECT date FROM stats.us_macro_identity")
            }
            existing_treasury_dates = {
                r["date"] for r in await conn.fetch("SELECT date FROM stats.us_treasury")
            }
            existing_index_pairs = {
                (r["code"], r["date"])
                for r in await conn.fetch("SELECT code, date FROM stats.us_index")
            }
            existing_short_rate_dates = {
                r["date"] for r in await conn.fetch("SELECT date FROM stats.us_short_rate")
            }
            missing_identity_dates = available_dates - existing_identity_dates
            missing_treasury_dates = available_treasury_dates - existing_treasury_dates
            missing_index_pairs = available_index_pairs - existing_index_pairs
            missing_short_rate_dates = (
                available_short_rate_dates - existing_short_rate_dates
            )
            # Newest-row refresh, index pairs + the short-rate frontier
            # date only. Index: the sina DINIW forex quote behind DXY is
            # an IN-TRADE intraday snapshot (16:00 CST download vs the
            # forex session running into the next morning), so the newest
            # us_index row a build inserts is a mid-session freeze that
            # the missing-pairs skip would otherwise never revisit.
            # Short rate: IORB is known AHEAD (FRED carries the announced
            # value before the session) while SOFR publishes ~08:00 ET the
            # NEXT business day — the frontier date can land IORB-only and
            # its SOFR arrives the following run. Re-upsert each code's /
            # the table's newest existing date still present in BOTH the
            # DB and the fresh CSVs (treasury rows arrive already settled;
            # refreshed dates are already in the identity — no
            # identity/treasury work).
            max_existing_index_date: dict[str, datetime.date] = {}
            for code, d in existing_index_pairs:
                if code not in max_existing_index_date or d > max_existing_index_date[code]:
                    max_existing_index_date[code] = d
            refresh_index_pairs = {p for p in available_index_pairs
                                   if p[1] == max_existing_index_date.get(p[0])}
            max_existing_short_rate_date = max(
                existing_short_rate_dates, default=None)
            if max_existing_short_rate_date in available_short_rate_dates:
                refresh_short_rate_dates = {max_existing_short_rate_date}
        logger.info(
            f"    [DB] missing: {len(missing_identity_dates):,} identity dates, "
            f"{len(missing_treasury_dates):,} treasury dates, "
            f"{len(missing_index_pairs):,} index code-dates, "
            f"{len(missing_short_rate_dates):,} short-rate dates"
        )
        if refresh_index_pairs:
            logger.info(f"    [DB] +{len(refresh_index_pairs)} newest-row refresh(es) "
                        "(last row per index re-upserted from the fresh CSVs)")
        if refresh_short_rate_dates:
            logger.info(f"    [DB] +{len(refresh_short_rate_dates)} short-rate frontier "
                        "refresh(es) (newest row re-upserted from the fresh CSVs)")

        insert_index_pairs = missing_index_pairs | refresh_index_pairs
        insert_short_rate_dates = missing_short_rate_dates | refresh_short_rate_dates
        if (
            not missing_identity_dates
            and not missing_treasury_dates
            and not insert_index_pairs
            and not insert_short_rate_dates
        ):
            logger.info("    [INFO] Database is up to date — no new US macro rows to insert")
            print_wall_time(t0)
            return

        # ------------------------------------------------------------------
        # (3) Emit rows filtered to the missing PKs
        # ------------------------------------------------------------------
        logger.info("\n[3/4] Emitting rows (missing keys + newest-row refreshes) …")
        identity_rows = [{"date": d} for d in sorted(missing_identity_dates)]
        treasury_rows = [
            r for r in all_treasury_rows if r["date"] in missing_treasury_dates
        ]
        index_rows = [
            r for r in all_index_rows
            if (r["code"], r["date"]) in insert_index_pairs
        ]
        short_rate_rows = [
            r for r in all_short_rate_rows if r["date"] in insert_short_rate_dates
        ]
        logger.info(f"    {len(identity_rows):,} identity rows, "
                    f"{len(treasury_rows):,} treasury rows, "
                    f"{len(index_rows):,} index rows, "
                    f"{len(short_rate_rows):,} short-rate rows")

        # ------------------------------------------------------------------
        # (4) Insert (identity first — the satellites FK it)
        # ------------------------------------------------------------------
        logger.info("\n[4/4] Inserting to database (identity → treasury + index + short-rate) …")
        if identity_rows:
            await self.insert_rows(conn, "stats.us_macro_identity", identity_rows,
                                   ["date"])
        if treasury_rows:
            await self.insert_rows(conn, "stats.us_treasury", treasury_rows,
                                   ["date"])
        if index_rows:
            await self.insert_rows(conn, "stats.us_index", index_rows,
                                   ["code", "date"])
        if short_rate_rows:
            await self.insert_rows(conn, "stats.us_short_rate", short_rate_rows,
                                   ["date"])

        print_wall_time(t0)
