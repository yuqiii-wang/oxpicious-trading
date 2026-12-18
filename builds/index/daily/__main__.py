"""builds.index.daily — Build CSIndex daily history to DATABASE
(missing-data-only, no intermediate CSV).

Reads the history CSV archive produced by download_csindex.py:
  • {code}_history.csv        (daily OHLCV + PE + amount)
  • {code}_1m.csv             (recent 1-month export, bilingual headers)

Also reads SZSE index daily CSVs (399001 / 399006), SSE index
trend snapshots (~200 SSE indices), and CNINDEX history (399303 / 399310 /
399311). All sources are concatenated, deduplicated (priority: CNINDEX >
SSE trend > SZSE > 1m > history), then PE is backfilled from CSIndex rows
that lost the dedup.

Computes moving averages (ma5, ma20, ma60, ma120, ma252) from daily close.

NOTE: 5-minute intraday bars (stats.index_intraday_5min) are NO LONGER built
here. Intraday is now streamed in real time by stream_sse_price.py. The
former tick-file resample / 5min build / has_intraday_5mins sync helpers
have been removed; the flag is now synced by stream_sse_price after each
index bar lands.

Missing-data detection flow (DAILY, latest-missing-dates):
  1. Query stats.index_tech_stats for one MAX(date) per code (single GROUP
     BY — rows are inserted per table in one transaction, so max >= d
     implies the row at d exists).
  2. Peek every source file's last date (byte-level; snapshot filename
     dates for SZSE/SSE) → the source grid latest date. A code is read at
     all only when it has no DB rows, carries stale rebuild keys, or its
     latest DB date is behind the grid latest.

With --archive (user-directed 2026-12-16): the archive repair mode
(_common.archive_compare) — every in-scope code's source CSVs are read
whole and compared against stats.index_basic_stats over the FULL
history, not just the newest dates: every (date, code) pair missing from
the DB anywhere in history AND every shared pair whose staged OHLCV
diverged from the stored row is recomputed (each planned code from its
earliest affected date onward — the MAs are path-dependent), through the
normal upsert write path. DB-only rows are reported, never deleted.
Mutually exclusive with --force / --date.

Usage:
  python -m builds.index.daily
  python -m builds.index.daily --force   (rebuild all daily tables)
  python -m builds.index.daily --date 2026-08-14   (force one date)
  python -m builds.index.daily --archive   (full source-vs-DB repair)

The :class:`DailyBuild` entry class (an :class:`IndexBuild` subclass —
inheritance mirrors the directory layout)
owns the runtime lifecycle + common argparse. It is ALSO embedded by the
builds.index orchestrator: construct it with a preset ``args`` namespace
and ``await child.amain()`` — no sys.argv mutation. Bootstrap-first
layout: the runtime setup runs before this module's imports.
"""

from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import sys
import time

from _common.build_commons import (
    print_build_header, print_wall_time, TODAY_STR,
    get_latest_dates_async, truncate_table_async,
)
from builds.index.daily.paths import CSINDEX_DIR
from _common.log_setup import setup_logging

from builds.index.__main__ import IndexBuild

logger = setup_logging("baseline")


async def _selfheal_stale_keys(
    conn, days: int, code: str | None = None,
) -> tuple[set, int, int]:
    """Recent (date, code) keys whose stored rows are incomplete and must be
    rebuilt from the local CSVs — the ``--refresh-estimated-days`` self-heal.

    Two staleness classes (window: ``days`` calendar days back):

      NULL-OHLC — ``stats.index_basic_stats`` rows gap-filled by a build that
      ran before the EOD CSV publish landed (the original heal);

      NULL-pe — ``stats.index_valuation`` rows inserted between the weekly
      CSIndex PE merges: the nightly OHLCV reaches the DB from SSE trend /
      SZSE / CNINDEX / BSE snapshots while the ``pe`` series lands only on the
      weekly ``downloads.index.csindex.pe`` cadence, so a row written in
      between carries ``pe = NULL`` forever unless it is re-upserted after the
      PE merge folds the values into the history CSVs (found 2026-11-26:
      every date since 2026-11-20 held 0 non-NULL pe, starving
      analysis.pe's index and industry legs).

    Codes CSIndex never serves re-upsert NULL (unchanged) — same accepted
    no-op as the NULL-OHLC rows whose CSVs still lack data. Returns
    (composite "YYYY-MM-DD|code" keys, n_ohl, n_pe) for the caller's log.
    """
    ohl_rows = await conn.fetch(
        """
        SELECT date, code
        FROM stats.index_basic_stats
        WHERE date >= CURRENT_DATE - ($1::int)
          AND (close IS NULL OR close::text = 'NaN'
               OR open IS NULL
               OR open::text = 'NaN')
        """
        + (" AND code = $2" if code is not None else ""),
        days, *([code] if code is not None else []),
    )
    pe_rows = await conn.fetch(
        """
        SELECT date, code
        FROM stats.index_valuation
        WHERE date >= CURRENT_DATE - ($1::int)
          AND pe IS NULL
        """
        + (" AND code = $2" if code is not None else ""),
        days, *([code] if code is not None else []),
    )
    keys = {f"{str(r['date'])[:10]}|{str(r['code'])}" for r in ohl_rows}
    keys |= {f"{str(r['date'])[:10]}|{str(r['code'])}" for r in pe_rows}
    return keys, len(ohl_rows), len(pe_rows)


class DailyBuild(IndexBuild):
    """``python -m builds.index.daily`` — CSIndex daily → DB.

    Embeddable: builds.index constructs this class with preset args and
    awaits amain() directly (phase 2 of the index build).
    """

    title = "BUILD CSINDEX DAILY  ·  missing-data-only → DATABASE"
    component = "baseline"

    def add_arguments(self, parser) -> None:
        self.add_date_range_args(parser)
        self.add_code_arg(parser)
        # --archive (the source-vs-DB repair run mode; user-directed
        # 2026-12-16) — the flag's usage contract (--force/--date
        # exclusion) is validated centrally in DataPipeline.parse_argv.
        self.add_archive_arg(parser)
        parser.add_argument(
            "--refresh-estimated-days",
            type=int,
            default=0,
            metavar="N",
            help=(
                "Treat (date, code) rows newer than N days that lack real "
                "OHLC (NULL/NaN open or close) or a PE value (NULL pe in "
                "stats.index_valuation) as MISSING so they are rebuilt "
                "from the local CSVs (upsert is idempotent; 0 = off). "
                "Self-heals rows gap-filled before the EOD CSV publish "
                "landed, and rows written between the weekly CSIndex PE "
                "merges. Used by the nightly builds.index run and "
                "the 'Build Yday Ref' chain."
            ),
        )

    def apply_args(self) -> None:
        # --date mode: mutual exclusion + parse (SystemExit 2 on bad input).
        self.forced_date = self.apply_date_force_args()
        if self.forced_date is not None:
            logger.info(f"[DATE MODE] Forced single-date build: {self.forced_date}")
        # Index codes are bare 6-digit codes (e.g. 000300) — strip the
        # exchange suffix normalize_code may have appended.
        self.code_filter = self.resolve_code_filter(strip_suffix=True)

    def header_fields(self) -> dict:
        return {
            "CSIndex dir": CSINDEX_DIR,
            "Code filter": self.code_filter or "(none — all indices)",
            "Forced date": str(self.forced_date) if self.forced_date else "(none)",
            "Today":       TODAY_STR,
        }

    async def run(self) -> None:
        from builds.index.daily.build_daily import DailyFrameBuilder
        from builds.index.daily.db_insert import insert_daily_to_db

        args = self.args
        code_filter = self.code_filter
        forced = self.forced_date

        if code_filter:
            logger.info(f"    [CODE FILTER] Restricting build to single index: {code_filter}")

        # ------------------------------------------------------------------
        # 1. Connect to DB and query latest date per code
        # ------------------------------------------------------------------
        logger.info("\n[1/3] Connecting to database and querying latest dates …")
        conn = await self.connect_db()

        try:
            if args.force:
                if code_filter:
                    # Single-code force mode: DELETE only this index's rows
                    # (FK children first, identity last) instead of truncating.
                    # stats.index_exts (FK child of index_identity via
                    # index_exts_code_date_fkey) must be cleared too — its
                    # rows are derivable and the next incremental builds.index
                    # run (phase 3 build_index_exts) recomputes the missing
                    # (date, code) rows.
                    logger.info(f"    [DB] Force mode for code {code_filter}: deleting existing rows for this code")
                    for tbl in ("stats.index_exts",
                                "stats.index_tech_stats",
                                "stats.index_valuation", "stats.index_basic_stats",
                                "stats.index_identity"):
                        await conn.execute(f"DELETE FROM {tbl} WHERE code = $1", code_filter)
                else:
                    logger.info("    [DB] Force mode: truncating existing daily tables")
                    # NOTE: stats.index_intraday_5min is owned by stream_sse_price.py
                    # (real-time SSE streaming) and is intentionally NOT truncated here.
                    for tbl in ("stats.index_tech_stats",
                                "stats.index_valuation", "stats.index_basic_stats",
                                "stats.index_identity"):
                        await truncate_table_async(conn, tbl)
                # Force mode: no DB rows → every code is fresh, everything loads.
                latest_dates: dict = {}
                stale_keys: set = set()
            elif self.args.archive:
                # --archive (user-directed 2026-12-16): the FULL source-vs-DB
                # comparison decides the plan — every in-scope code's source
                # files are read whole (latest_dates empty = the incremental
                # MAX(date)-per-code / tail-read / date gates are off), then
                # the comparison below finds every (date, code) missing from
                # stats.index_basic_stats ANYWHERE in history plus every
                # shared pair whose staged OHLCV diverged from the stored
                # row. db-only rows are reported by the plan, never deleted.
                latest_dates: dict = {}
                stale_keys: set = set()
                logger.info("    [ARCHIVE] full-history source read for the "
                            "source-vs-DB comparison")
            elif code_filter:
                # Single-code mode: only check this index's latest date so dates
                # loaded for OTHER indices don't mask this code's gaps.
                row = await conn.fetchrow(
                    "SELECT max(date) AS max_date FROM stats.index_tech_stats WHERE code = $1",
                    code_filter,
                )
                latest_dates = {code_filter: row["max_date"].isoformat()} \
                    if row and row["max_date"] else {}
                logger.info(f"    [DB] code {code_filter} latest date in stats.index_tech_stats: "
                      f"{latest_dates.get(code_filter) or '(none)'}")
                # Self-heal applies in single-code mode too — a --code rerun
                # after the CSV publish lands is exactly when NULL-OHLC /
                # NULL-pe rows need rebuilding (the criterion must not be
                # silently ignored).
                stale_keys: set = set()
                if args.refresh_estimated_days > 0 and forced is None:
                    stale_keys, n_ohl, n_pe = await _selfheal_stale_keys(
                        conn, args.refresh_estimated_days, code=code_filter)
                    logger.info(
                        f"    [DB] refresh-estimated({args.refresh_estimated_days}d, "
                        f"code {code_filter}): "
                        f"{n_ohl:,} NULL-OHLC + {n_pe:,} NULL-pe keys "
                        f"marked for rebuild",
                    )
            else:
                # Latest-missing-dates check: one MAX(date) per code from
                # stats.index_tech_stats (the LAST table in the insert sequence)
                # instead of loading every (date, code) pair. Rows are inserted
                # per table in a single transaction, so a code's max date >= d
                # implies the row at d exists — only dates AFTER the max can be
                # missing. If tech_stats lacks a row entirely, all four tables
                # are re-upserted (upsert is idempotent).
                latest_dates = {
                    str(c): str(d)[:10]
                    for c, d in (await get_latest_dates_async(
                        conn, "stats.index_tech_stats", ["code"])).items()
                }
                n_dates = len(latest_dates)
                logger.info(f"    [DB] {n_dates:,} index codes in stats.index_tech_stats; "
                      f"latest {max(latest_dates.values()) if latest_dates else '(none)'}")

                # Self-heal: recent NULL-OHLC/NULL-close/NULL-pe rows are
                # stale keys — they are rebuilt from the local CSVs. Covers
                # rows gap-filled by a build that ran before the EOD CSV
                # publish landed, and rows whose pe arrives later on the
                # weekly CSIndex PE merge; rows whose CSVs still lack the
                # data are re-upserted as NULL (unchanged). --date mode skips
                # the self-heal: single-date scope only (the forced date is
                # always rebuilt regardless of its row state).
                stale_keys: set = set()
                if args.refresh_estimated_days > 0 and forced is None:
                    stale_keys, n_ohl, n_pe = await _selfheal_stale_keys(
                        conn, args.refresh_estimated_days)
                    if stale_keys:
                        logger.info(
                            f"    [DB] refresh-estimated({args.refresh_estimated_days}d): "
                            f"{n_ohl:,} NULL-OHLC + {n_pe:,} NULL-pe keys "
                            f"marked for rebuild",
                        )
                    else:
                        logger.info(
                            f"    [DB] refresh-estimated({args.refresh_estimated_days}d): "
                            f"no NULL-OHLC / NULL-pe rows in window",
                        )

            # ------------------------------------------------------------------
            # 2. Build daily frame (latest-missing-dates only)
            # ------------------------------------------------------------------
            logger.info("\n[2/3] Building daily history frame (latest missing dates only) …")

            daily_df = await DailyFrameBuilder().run(latest_dates,
                                                     stale_keys=stale_keys,
                                                     code_filter=code_filter,
                                                     forced_date=forced.isoformat() if forced else None)

            # --date availability gate: no source CSV row exists at the
            # forced date — same contract as forced_date_scope.
            if forced is not None and (daily_df is None or len(daily_df) == 0):
                logger.error(f"[FATAL] --date {forced}: no data for this date in "
                      f"index daily source CSVs")
                raise SystemExit(1)

            # (--code filtering is pushed down into build_daily_df / loaders —
            # only this code's source files are ever read.)

            # ------------------------------------------------------------------
            # 2b. --archive: the FULL source-vs-DB comparison decides the plan
            # (the _common.archive_compare contract — user-directed 2026-12-16)
            # ------------------------------------------------------------------
            if args.archive:
                if daily_df is None or len(daily_df) == 0:
                    logger.info("    [ARCHIVE] no source rows loaded — "
                                "nothing to compare")
                    return
                import numpy as np
                import pandas as pd

                from _common.archive_compare import (
                    ArchiveComparison, CallableSourceAdapter,
                )
                from _common.df_utils import host_array, safe_columns

                # Value compare ONLY the staged OHLCV/amount columns the
                # build writes into stats.index_basic_stats — change/PE/MAs
                # are derived or ride the satellite tables and are
                # regenerated by the recompute (never compared).
                src_cols = set(safe_columns(daily_df))
                value_cols = tuple(
                    c for c in ("open", "high", "low", "close",
                                "trading_shares", "trading_amount")
                    if c in src_cols)
                comparison = ArchiveComparison(
                    source=CallableSourceAdapter(
                        loader=lambda: daily_df,
                        key_cols=("date", "code"),
                        value_cols=value_cols,
                        label="index daily source CSVs (full history)",
                    ),
                    target_table="stats.index_basic_stats",
                    conn=conn,
                    scope_values=[code_filter] if code_filter else None,
                    # NUMERIC(18,4)/(24,4) storage rounds the write to 4 dp
                    # (≤5e-5 error) — the default 1e-6 tolerance would read
                    # every stored row as divergent, so compare at 1e-4.
                    atol=1e-4,
                    logger=logger,
                )
                plan = await comparison.run()
                if plan.is_noop:
                    logger.info("    [ARCHIVE] plan is a no-op — "
                                "stats.index_basic_stats matches the source")
                    return
                # Path-dependent restatement (rule: recompute from the
                # earliest affected date per code): an interior repair
                # changes every MA/EMA/MACD AFTER it, so each planned code
                # recomputes its whole tail — identity / valuation /
                # tech_stats ride the same (code, date) rows through the
                # normal insert (upsert-only, idempotent).
                earliest = {
                    code: min(dates) for code, dates
                    in comparison.missing_dates_by_scope().items()}
                codes_l = np.asarray(host_array(daily_df["code"])).tolist()
                dates_l = np.asarray(
                    host_array(daily_df["date"])
                ).astype("datetime64[D]").tolist()
                keep = np.array(
                    [code in earliest and d >= earliest[code]
                     for code, d in zip(codes_l, dates_l)], dtype=bool)
                n_before = len(daily_df)
                # RAW ndarray bool mask (the pe_scope idiom) — never a
                # pd.Series(host_ndarray, index=...) hybrid (banned under
                # cudf.pandas: garbage-length Series risk).
                daily_df = daily_df[keep].reset_index(drop=True)
                logger.info(
                    f"    [ARCHIVE] recompute scope: {len(daily_df):,} of "
                    f"{n_before:,} rows ({len(earliest)} codes restated "
                    f"from their earliest affected date)")

            # ------------------------------------------------------------------
            # 3. Insert to database
            # ------------------------------------------------------------------
            logger.info("\n[3/3] Inserting daily data to database …")
            new_daily = await insert_daily_to_db(conn, daily_df)

            logger.info(f"    → Total new daily rows inserted: {new_daily:,}")

        finally:
            await conn.close()


if __name__ == "__main__":
    DailyBuild().execute()
