"""Entry point for analysis.margins.industry_stocks.

Run via ``python -m analysis.margins.industry_stocks``.

The composition-based industry STOCK margin build — a SEPARATE entry
point + table beside ``analysis.margins`` (which owns the per-stock
primary-industry mapping). The industry's stock-side RONGZI margin is
aggregated over its ASSIGNED-INDEX COMPOSITIONS (the
stats.industry_basic_stats membership pattern — the DISTINCT
(industry_id, stock_code) union of member indices' composition
snapshots, temporal extrapolation), intersected with the active-rongzi
universe, and written to ``analysis.margin_industry_stock_composition``
(SUM rz_* + the *_norm member AVERAGES over non-null non-zero members).
Serves the Margin Trends 'industry' attribution Stock category.

Pipeline (default: incremental — skip dates already in the target;
``--force``: truncate-then-recompute):

  1. Determine ``ref_date`` = MAX(date) over the stock margin source
     (the universe filter's reference — reuses analysis.margins'
     fetch_latest_source_date).
  2. Targets: force → all dates. Incremental → the dates in the source
     but missing from the target table UNION the trailing-rewrite
     window (the 6 most recent source dates — the margin CSVs land T+1
     and repair late; the missing-date probe never revisits a
     build-time hole whose rows exist). Early exit when empty.
  3. Membership: the composition union (composition_membership sql
     view) intersected with the active-rongzi universe (codes with
     rz_balance > 0 in the last 30 calendar days — the SAME admission
     analysis.margins applies to its stock side).
  4. History: force → the member codes' FULL rz_balance / rz_buy
     history; incremental → the widened window around the targets
     (± INTERP_FETCH_EXPAND_DAYS calendar days — the member-level
     interpolation is positional and needs the neighboring rows as
     anchors; the computed output is filtered back to the targets
     before the write).
  4b. MarginHistoryInterpolator — the analysis-layer smoothing pass
     (linear bridges across <= 10-row NULL/0 runs, trailing hold <= 5
     rows; the SRC stats tables stay raw).
  5. compute_composition_industry_stats — per-(date, industry_id) SUM +
     member-average aggregation over the composition-union membership
     (a stock fans out to every industry holding it), VRAM-fit batched
     along industry edges.
  6. Insert: force → truncate + chunked COPY; incremental → upsert the
     target dates (ON CONFLICT DO UPDATE).
  7. Register in analysis.analysis_identity.

With --archive (user-directed 2026-12-16): the archive repair mode
(_common.archive_compare) — the source-of-record dates (the DISTINCT
dates of stats.stock_liquidity_margin, via the engine's callable
adapter so the fetch stays a DISTINCT read; the composition snapshots
of stats.industry_basic_stats are MEMBERSHIP, not target keys — the
target's grain is (industry_id, date)) are compared against
analysis.margin_industry_stock_composition over the FULL history and
exactly the missing dates are computed and upserted; the
trailing-rewrite window (the T+1 CSV staleness hedge) is dropped in
this mode; rows stored on dates the source no longer holds are
reported (db-only), never deleted. Mutually exclusive with
--force / --date.
"""
from __future__ import annotations

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST come before the imports below (which transitively
# import pandas).
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import datetime

from _common.build_commons import (
    truncate_table_async,
    find_missing_analysis_dates,
)
from _common.db_commons import (
    copy_or_upsert_split_async,
    copy_frame_chunked_async,
)

import pandas as pd

from _common.log_setup import setup_logging
from _common.data_analysis import DataAnalysis
from _common.df_utils import host_unique

from analysis.margins.config import SRC_TABLE_STOCK
from analysis.margins.pipeline import (
    fetch_latest_source_date,
    fetch_recent_source_dates,
)
from analysis.margins.fetch import (
    fetch_active_rongzi_codes,
    fetch_margin_history,
)
from analysis.margins.interpolate import (
    MarginHistoryInterpolator,
    MAX_INTERP_SPAN,
    MAX_TRAILING_FILL_ROWS,
)
from analysis.margins.industry_stocks.config import (
    TABLE,
    SRC_TABLE,
    INSERT_COLUMNS,
    NUMERIC_COLS,
    IDENTITY_NAME,
    IDENTITY_DESCRIPTION,
    TRAILING_REWRITE_DATES,
    INTERP_FETCH_EXPAND_DAYS,
)
from analysis.margins.industry_stocks.fetch import (
    fetch_composition_membership,
    fetch_margin_history_by_dates_codes,
)
from analysis.margins.industry_stocks.compute import (
    compute_composition_industry_stats,
)
from analysis._common import sanitize_for_db_insert

logger = setup_logging("margins_industry_stocks")


class MarginsIndustryStockComposition(DataAnalysis):
    """``python -m analysis.margins.industry_stocks`` — the
    composition-union industry STOCK margin build."""

    title = ("ANALYZE MARGINS INDUSTRY STOCK COMPOSITION "
             "(composition-union stock margin per industry)")
    component = "margins_industry_stocks"

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)

    def header_fields(self) -> dict:
        return {
            "index_table": TABLE,
            "mode": "FORCE (full recompute)" if self.args.force
                    else "archive (full source-vs-DB comparison)"
                    if self.args.archive
                    else "incremental (missing dates + trailing rewrite)",
        }

    async def run(self) -> None:
        conn = self.conn
        read_conn = self.read_conn
        force = self.args.force

        # ---- Step 0: ref_date (MAX over the stock margin source) ------
        logger.info("\n[0/4] Determining ref_date (MAX date over "
              f"{SRC_TABLE})...")
        ref_date = await fetch_latest_source_date(read_conn, ["stock"])
        logger.info(f"    -> ref_date = {ref_date}")

        # ---- Step 1: targets ------------------------------------------
        target_dates: set | None = None
        if force:
            logger.info("\n[1/4] FORCE mode — all dates (truncate-then-"
                  "recompute).")
        elif self.args.archive:
            # --archive (user-directed 2026-12-16): the FULL source-vs-DB
            # comparison via the engine — the source-of-record dates
            # (DISTINCT dates of stats.stock_liquidity_margin, wrapped as
            # the task's own loader so the fetch stays a DISTINCT read —
            # the raw table holds ~10M member rows for ~1.5k dates) vs
            # analysis.margin_industry_stock_composition over the whole
            # history. The composition snapshots are membership, not
            # target keys (the target's grain is (industry_id, date)).
            # db-only rows are REPORTED by the plan summary, never
            # deleted; exactly the missing dates are computed (no
            # trailing-rewrite hedge — the upsert never purges).
            import pandas as _pd
            from _common.archive_compare import (
                ArchiveComparison,
                CallableSourceAdapter,
            )

            async def _source_dates() -> _pd.DataFrame:
                rows = await read_conn.fetch(
                    f"SELECT DISTINCT date FROM {SRC_TABLE} "
                    "WHERE date IS NOT NULL")
                return _pd.DataFrame(
                    {"date": [r["date"] for r in rows]})

            logger.info("\n[1/4] [archive] comparing %s dates vs %s over "
                        "the FULL history...", SRC_TABLE, TABLE)
            comparison = ArchiveComparison(
                source=CallableSourceAdapter(
                    _source_dates, ("date",),
                    label=f"distinct dates of {SRC_TABLE}",
                ),
                target_table=TABLE,
                conn=conn,
                logger=logger,
            )
            plan = await comparison.run()
            if plan.is_noop:
                logger.info(
                    "    -> archive plan is a no-op; nothing to do.")
                return
            target_dates = set(plan.recompute_dates)
            logger.info("[1/4] %d archive recompute date(s): %s .. %s",
                        len(target_dates), min(target_dates),
                        max(target_dates))
        else:
            missing = await find_missing_analysis_dates(
                conn, TABLE, [SRC_TABLE],
            )
            rewrite = await fetch_recent_source_dates(
                conn, [SRC_TABLE], k=TRAILING_REWRITE_DATES,
            )
            target_dates = missing | rewrite
            logger.info(f"\n[1/4] Incremental targets: {len(missing)} "
                  f"missing + {len(rewrite)} trailing-rewrite dates")
            if not target_dates:
                logger.info("    -> DB is up to date; nothing to do.")
                return

        # ---- Step 2: membership ∩ active-rongzi universe --------------
        logger.info("\n[2/4] Fetching composition-union membership + "
              "active-rongzi universe...")
        membership = await fetch_composition_membership(read_conn)
        logger.info(f"    -> {len(membership):,} (industry, stock) "
              f"membership rows")
        active_codes = await fetch_active_rongzi_codes(
            read_conn, "stock", ref_date=ref_date,
        )
        logger.info(f"    -> {len(active_codes):,} active stock codes")
        n_before = len(membership)
        membership = membership[
            membership["stock_code"].isin(list(active_codes))
        ].reset_index(drop=True)
        logger.info(f"    -> {len(membership):,} membership rows in "
              f"universe ({n_before - len(membership):,} stale members "
              f"dropped)")
        if membership.empty:
            logger.info("    -> no members in universe; nothing to build.")
            return
        member_codes = list(host_unique(membership["stock_code"]))
        logger.info(f"    -> {len(member_codes):,} distinct member codes")

        # ---- Step 3: history + interpolation ---------------------------
        if force:
            logger.info(f"\n[3/4] Fetching FULL rz_balance + rz_buy "
                  f"history for {len(member_codes):,} member codes...")
            history = await fetch_margin_history(
                read_conn, "stock", member_codes,
            )
        else:
            expand = datetime.timedelta(days=INTERP_FETCH_EXPAND_DAYS)
            window = (
                {d + expand for d in target_dates}
                | {d - expand for d in target_dates}
                | set(target_dates)
            )
            logger.info(f"\n[3/4] Fetching the widened incremental window "
                  f"({len(window)} dates, ±{INTERP_FETCH_EXPAND_DAYS}d "
                  f"around targets) for {len(member_codes):,} member "
                  f"codes...")
            history = await fetch_margin_history_by_dates_codes(
                read_conn, SRC_TABLE, window, member_codes,
            )
        logger.info(f"    -> {len(history):,} rows")

        logger.info(f"    [3b] Interpolating member series (bridges <= "
              f"{MAX_INTERP_SPAN}-row gaps, trailing hold <= "
              f"{MAX_TRAILING_FILL_ROWS} rows)...")
        history = MarginHistoryInterpolator().run(history)

        # ---- Step 4: aggregate + insert ---------------------------------
        logger.info("\n[4/4] Aggregating per (date, industry_id) over the "
              "composition-union membership...")
        industry_stats = compute_composition_industry_stats(
            history, membership,
        )
        n_industries = (
            industry_stats["industry_id"].nunique()
            if not industry_stats.empty else 0
        )
        logger.info(f"    -> {len(industry_stats):,} rows across "
              f"{n_industries} industries")

        if not force and target_dates is not None and \
                not industry_stats.empty:
            n_before = len(industry_stats)
            industry_stats = industry_stats[
                industry_stats["date"].isin(list(target_dates))
            ].reset_index(drop=True)
            logger.info(f"    -> incremental filter: "
                  f"{len(industry_stats):,} of {n_before:,} rows are in "
                  f"target_dates")

        if industry_stats.empty:
            logger.info("    -> no rows to insert" if force else
                  "    -> no new rows to upsert")
        elif force:
            logger.info(f"    Truncating {TABLE} and inserting...")
            await truncate_table_async(conn, TABLE)
            n = await copy_frame_chunked_async(
                conn, TABLE, industry_stats,
                columns=INSERT_COLUMNS,
                numeric_cols=NUMERIC_COLS, round_to=4,
                label="industry_stocks",
            )
            logger.info(f"    -> COPY-inserted {n:,} rows")
        else:
            rows = sanitize_for_db_insert(
                industry_stats[INSERT_COLUMNS],
                numeric_cols=NUMERIC_COLS, round_to=4,
            )
            n_copied, n_upserted = await copy_or_upsert_split_async(
                conn, TABLE, rows,
                key_columns=["industry_id", "date"],
            )
            n = n_copied + n_upserted
            via = "COPY" if n_copied > 0 and n_upserted == 0 else \
                  f"COPY+upsert ({n_copied}+{n_upserted})" if n_copied > 0 else \
                  "upsert"
            logger.info(f"    -> inserted {n:,} rows via {via}")

        # ---- Step 5: register in analysis_identity ----------------------
        logger.info("\n[5/4] Registering in analysis.analysis_identity...")
        await self.upsert_identity(
            IDENTITY_NAME, IDENTITY_NAME, IDENTITY_DESCRIPTION,
        )


if __name__ == "__main__":
    MarginsIndustryStockComposition().execute()
