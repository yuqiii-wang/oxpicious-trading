"""Entry point for analysis.market_beta (downstream analysis steps).

Run via ``python -m analysis.market_beta``.

The per-industry BASELINE aggregation (formerly steps 1-6 of this module)
was MIGRATED (2026-08-24) to ``builds.industry`` → ``stats.industry_basic_stats``
(renamed from ``analysis.market_beta``; mean_price rehooked to
mean_close + mean_open/high/low added). This module now runs ONLY the
downstream analysis steps that READ from the baseline table.

Correlations are DISABLED BY DEFAULT — run them separately via
``python -m analysis.market_beta.corr`` (incremental / --force), or
opt back into the combined pipeline with ``--with-corr``.

Pipeline
  0. Determine target dates. --with-corr only: source dates that are
     POTENTIAL window END dates on the stats.industry_basic_stats calendar
     grid but NOT yet covered by a computed window end in
     analysis.industry_correlations (correlations.find_missing_corr_window_ends).
     Default (no corr): run the cross-stats producer first (it manages its
     OWN missing-date detection), then target dates = the stats.cross_stats
     dates with (date, industry) units still missing primary-key rows in
     industry_attributions — broad-market, member-index or equal-variant;
     never written, or half-written by a run that died between row classes
     (attributions.find_missing_attribution_dates).
     --force truncates hypes_and_drains first (plus correlations ONLY
     with --with-corr); industry_attributions is truncated INSIDE its
     step, after its once-per-run warm-up is staged, so a run killed
     during that pass leaves the stored table intact. (The baseline
     table is owned by builds.industry and is NOT truncated here — use
     ``python -m builds.industry --force`` to rebuild it.)
  1. INTERNAL STEP (--with-corr only): windowed MA-curve correlations of
     industries' mean_close series -> analysis.industry_correlations (see
     correlations.py). Reuses the same DB connection.
  2. INTERNAL STEP: populate the pair-grain rows of stats.cross_stats
     (builds.cross_stats.runner.run_cross_stats — composition overlap +
     ETF-market liquidity, Index x Index; corr via the --corr sub-command).
     Reuses the same DB connection. It manages its OWN target_dates
     (missing from stats.cross_stats vs stats.index_identity)
     since its missing dates can differ from correlations' missing dates.
     (Skipped when it already ran in step 0 — default incremental mode.)
  3. INTERNAL STEP: aggregate stats.cross_stats (sec_type='index')
     shared_weight to the industry level -> analysis.industry_attributions
     (see attributions.py). Depends on step 2 being populated first;
     exits gracefully if empty.
  4. INTERNAL STEP: aggregate stats.index_exts.total_etf_trading_amount
     to the industry level -> analysis.industry_etf_contribution (see
     etf_contribution.py). Depends on stats.index_exts (builds.index
     exts phase) being populated first; exits gracefully if it has no
     non-NULL ETF amounts.
  5. INTERNAL STEP: pre-compute top-5 (HYPE) + bottom-5 (DRAIN)
     industries -> analysis.industry_hypes_and_drains (see
     hypes_and_drains.py). Depends on step 3 (attributions) being
     populated first. Incremental (missing dates + warm-up-scoped
     slice); force cascades from the parent.
  6. INTERNAL STEP: per-industry daily pct-change bucket counts ->
     analysis.industry_stock_change_dist (see stock_attribution.py; the
     Stock Attribution audit on the Market Beta page). Self-managing
     incremental — its source calendar (stats.stock_basic_stats) is
     independent of the cross_stats grid, so it detects its OWN missing
     dates and also runs on the "attribution dates up to date" early-exit
     paths.

Default (incremental, no-corr) mode:
  Step 2 runs first and populates any missing cross_stats pair dates; then
  only the dates with missing rows in industry_attributions are
  (re)computed in steps 3/4. Step 6 self-detects its own missing dates
  either way.

--force mode:
  Truncates analysis.industry_hypes_and_drains +
  industry_stock_change_dist (plus analysis.industry_correlations with
  --with-corr) up front; industry_attributions is truncated inside its
  own step once its warm-up is staged. Then all downstream rows are
  recomputed (the baseline stats.industry_basic_stats is NOT truncated
  — it is rebuilt by ``python -m builds.industry --force``).

With --archive (user-directed 2026-12-16): the archive repair mode —
the plan IS the attribution-date compare the missing-attribution
planner already runs (find_missing_attribution_dates: the FULL-HISTORY
(date, industry) unit-completeness anti-join of the source-of-record
stats.cross_stats — itself built from stats.industry_basic_stats /
sec_composition / index_exts — vs analysis.industry_attributions'
three row classes). Nothing truncates (the --force path is excluded
with --archive); the etf_contribution / hypes_and_drains /
hypes_seasonal / stock_change_dist satellites ride the same dates as
they always do. Rows stored on dates the source calendar no longer
holds are REPORTED (db-only), never deleted. The rendered engine
views are not substituted: the plan's grain — per-row-class unit
completeness — is finer than any key compare they can express.
Mutually exclusive with --force / --date.
"""
from __future__ import annotations

import datetime  # noqa: F401  (type hints below)
from typing import Optional, Set

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST run before the pandas-importing modules below.
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from _common.build_commons import (
    truncate_table_async,
)

from analysis.market_beta.correlations import (
    run_correlations,
    find_missing_corr_window_ends,
    TABLE as CORRELATIONS_TABLE,
)
from analysis.market_beta.attributions import (
    run_attributions,
    find_missing_attribution_dates,
    find_rolling_backfill_dates,
    TABLE as ATTRIBUTIONS_TABLE,
)
from analysis.market_beta.etf_contribution import (
    run_etf_contribution,
    TABLE as ETF_CONTRIBUTION_TABLE,
)
from analysis.market_beta.hypes_and_drains import (
    run_hypes_and_drains,
    TABLE as HYPES_DRAINS_TABLE,
)
from analysis.market_beta.stock_attribution import (
    run_stock_attribution,
    TABLE as STOCK_ATTRIBUTION_TABLE,
)
from builds.cross_stats.runner import (
    run_cross_stats,
)

from _common.log_setup import setup_logging
from _common.data_analysis import DataAnalysis

logger = setup_logging("market_beta")

# The industry BASELINE table (owned by builds.industry). This module only
# READS from it — the correlations step consumes its mean_close series.
BASELINE_TABLE = "stats.industry_basic_stats"


async def _report_attribution_db_only(conn, read_conn) -> None:
    """--archive db-only report (user-directed 2026-12-16): dates
    analysis.industry_attributions holds that its source-of-record
    calendar (stats.cross_stats — the attribution source the
    missing-attribution plan diffs against) does not. REPORT ONLY —
    never deleted."""
    source_dates = {
        r["date"] for r in await read_conn.fetch(
            "SELECT DISTINCT date FROM stats.cross_stats")
    }
    rows = await conn.fetch(
        "SELECT DISTINCT date FROM analysis.industry_attributions")
    db_only = sorted({r["date"] for r in rows} - source_dates)
    if db_only:
        logger.info(
            "    -> [archive] industry_attributions: %d date(s) stored "
            "but not in stats.cross_stats (db-only, report-only): "
            "%s .. %s", len(db_only), db_only[0], db_only[-1])


async def _up_to_date_checks(analysis: DataAnalysis, conn) -> None:
    """Post-detection checks for the 'no missing target dates' branch.

    Even when no incremental target dates are missing, the attributions
    table can hold rows with NULL rolling price columns (e.g. after
    adding benchmark_non_this_industry_rolling_* columns via ALTER
    TABLE, or an interrupted run) — detected by
    find_rolling_backfill_dates and repaired IN PLACE: only the affected
    dates are re-derived, each date batch purged + re-inserted in ONE
    transaction. The former guard force-rebuilt the WHOLE table instead —
    a truncate followed by an 11-17 h rebuild, killed twice mid-way
    (2026-11-20 and 2026-11-24) and each time leaving 900-1,600 dates to
    catch up.
    The hypes_and_drains table might also be empty (first run after the
    SQL migration). Exits after the checks (prints wall time + returns).
    """
    repair = await find_rolling_backfill_dates(conn)
    if repair:
        logger.info(f"    -> industry_attributions has NULL rolling price "
              f"columns on {len(repair)} date(s) "
              f"({min(repair)} .. {max(repair)}) — re-deriving those "
              f"dates in place (no truncate)...")
        repaired = await run_attributions(conn, repair_dates=repair)
        # Rankings are a function of the stored attributions rows —
        # refresh them for the dates whose rows were just replaced.
        await run_hypes_and_drains(conn, read_conn=analysis.read_conn,
                                   refresh_dates=repaired)
    else:
        n_hd = await conn.fetchval(
            "SELECT COUNT(*) FROM analysis.industry_hypes_and_drains"
        )
        if not n_hd:
            logger.info("    -> hypes_and_drains table empty — "
                  "populating...")
            await run_hypes_and_drains(conn, read_conn=analysis.read_conn,
                                       force=True)
        else:
            # hypes_and_drains self-managing incremental pass (cheap
            # no-op when its dates are already covered): heals a run
            # that died between the attributions and hypes steps
            # without paying the full rebuild.
            await run_hypes_and_drains(conn, read_conn=analysis.read_conn)


class MarketBetaAnalysis(DataAnalysis):
    """``python -m analysis.market_beta`` — downstream steps.

    The old conn-before-header + two-branch structure is normalized by
    the DataAnalysis amain() template: one header (title switches for
    --etf-only via header_fields()), one connection, then run().
    """

    component = "market_beta"

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)
        parser.add_argument(
            "--with-corr", action="store_true",
            help="ALSO run the correlations step (analysis."
                 "industry_correlations). Disabled by default — run "
                 "'python -m analysis.market_beta.corr' separately "
                 "instead.",
        )
        parser.add_argument(
            "--etf-only", action="store_true",
            help="Run ONLY the etf_contribution step (force=True: truncate "
                 "analysis.industry_etf_contribution and recompute all rows). "
                 "Use after rebuilding stats.index_exts (builds.index exts "
                 "phase) when ETF amounts changed — the incremental path "
                 "would otherwise skip it because no attribution dates are "
                 "missing.",
        )

    def apply_args(self) -> None:
        # Title depends on the mode — set BEFORE amain() prints the header.
        if self.args.etf_only:
            self.title = "ANALYZE INDUSTRY SENTIMENTS — ETF CONTRIBUTION ONLY"
        else:
            self.title = ("ANALYZE INDUSTRY SENTIMENTS "
                          "(downstream steps; baseline source: "
                          "stats.industry_basic_stats)")

    def header_fields(self) -> dict:
        return {
            "source_table": BASELINE_TABLE,
            "mode": "etf-only (truncate + full recompute of "
                    "industry_etf_contribution)" if self.args.etf_only
                    else "FORCE (full downstream recompute)" if self.args.force
                    else "archive (full source-vs-DB comparison)"
                    if self.args.archive
                    else "incremental (missing dates only)",
        }

    async def run(self) -> None:
        conn = self.conn
        # Lag-gated replica read route (amain opened it; the primary
        # itself when the WAL gate failed) — SOURCE reads only.
        read_conn = self.read_conn
        args = self.args

        if args.etf_only:
            await run_etf_contribution(conn, read_conn=read_conn, force=True)
            return

        ran_perf = False  # step 2 already executed in step 0?
        # ---- Step 0: determine target dates -------------------------------
        if args.force:
            tables = ("hypes_and_drains + stock_change_dist")
            if args.with_corr:
                tables = "correlations + " + tables
            logger.info(f"\n[0/6] Force mode: truncating downstream tables "
                  f"({tables})...")
            if args.with_corr:
                await truncate_table_async(conn, CORRELATIONS_TABLE)
            # industry_attributions is NOT truncated here: run_attributions
            # stages its warm-up FIRST and truncates only when the cheap
            # date-batched writes begin, so a --force run killed during
            # the expensive pass leaves the stored table intact (it used
            # to sit empty for the whole 11-17 h rebuild).
            await truncate_table_async(conn, HYPES_DRAINS_TABLE)
            await truncate_table_async(conn, STOCK_ATTRIBUTION_TABLE)
            target_dates: Optional[Set[datetime.date]] = None
            logger.info("    -> truncated (industry_attributions truncates "
                  "inside its step, after its warm-up is staged); will "
                  "recompute all downstream rows (baseline table untouched "
                  "— rebuild it via 'python -m builds.industry --force')")
        elif args.with_corr:
            logger.info("\n[0/6] Detecting missing corr windows "
                  "(source: industry_basic_stats vs correlations)...")
            # Window-end detection: the correlations table is keyed by
            # window START dates (which lag the source calendar by
            # design), so raw-date comparison would never converge.
            # find_missing_corr_window_ends compares POTENTIAL window
            # END dates on the calendar grid against covered ends
            # (start_date + W - 1 where the corr is non-NULL).
            target_dates = await find_missing_corr_window_ends(conn)
            logger.info(f"    -> {len(target_dates)} corr windows missing from "
                  f"{CORRELATIONS_TABLE}")
            if not target_dates:
                # Even when correlations is up to date,
                # stats.cross_stats (an independent producer
                # sourcing from index_identity + sec_composition +
                # index_exts) may have missing dates. Run it FIRST so
                # the backfill + downstream aggregations read a current
                # stats.cross_stats.
                await run_cross_stats(conn, force=False)
                await run_stock_attribution(conn, read_conn=read_conn)
                await _up_to_date_checks(self, conn)
                return
        else:
            logger.info("\n[0/6] Correlations SKIPPED (disabled by default — "
                  "run 'python -m analysis.market_beta.corr' "
                  "separately, or pass --with-corr).")
            # Step 2 runs FIRST here: it manages its own missing-date
            # detection, and the downstream target dates below are the
            # source dates with (date, industry) units still missing
            # primary-key rows in industry_attributions — never written,
            # or half-written by a run that died between row classes.
            await run_cross_stats(conn, force=False)
            ran_perf = True
            target_dates = await find_missing_attribution_dates(conn)
            logger.info(f"    -> {len(target_dates)} date(s) with missing "
                  f"rows in {ATTRIBUTIONS_TABLE}")
            if self.args.archive:
                # --archive (user-directed 2026-12-16): the plan above IS
                # the FULL-HISTORY source-vs-DB attribution-date compare
                # (the unit-completeness anti-join the planner
                # implements); nothing truncates (--force is excluded
                # with --archive) and db-only dates are reported, never
                # deleted.
                await _report_attribution_db_only(conn, read_conn)
            if not target_dates:
                # Attributions are up to date, but the stock-attribution
                # step follows the stock daily build's OWN calendar —
                # give it its self-managing incremental pass too.
                await run_stock_attribution(conn, read_conn=read_conn)
                await _up_to_date_checks(self, conn)
                return

        # ---- Step 1: INTERNAL correlations step (--with-corr only) ------
        # Pairwise windowed MA-curve correlation of industries'
        # mean_close series -> analysis.industry_correlations. Reuses
        # this same connection. See correlations.py for the full
        # pipeline. Passes target_dates so correlations are computed
        # only for missing dates (force flag cascades from the parent).
        if args.with_corr:
            await run_correlations(conn, target_dates=target_dates,
                                   force=args.force)
        else:
            logger.info("\n[1/6] correlations step skipped (disabled).")

        # ---- Step 2: INTERNAL cross-stats producer ----------------------
        # Populate the pair-grain rows of stats.cross_stats (composition
        # overlap + ETF-market liquidity, Index x Index). Reuses this same
        # connection. It manages its OWN target_dates (its missing dates can
        # differ from correlations' missing dates). Force flag cascades from
        # the parent (force mode truncates + fully recomputes).
        if not ran_perf:
            await run_cross_stats(conn, force=args.force)

        # ---- Step 3: INTERNAL attributions step -------------------------
        # Aggregate stats.cross_stats (sec_type='index') shared_weight to the
        # industry level -> analysis.industry_attributions. Reuses this same
        # connection. See attributions/ for the full pipeline. Exits
        # gracefully if stats.cross_stats has no index rows. The warm-up
        # chain is staged once per run; the date batches read the staged
        # rows. Returns the dates it wrote.
        written = await run_attributions(conn, target_dates=target_dates,
                                         force=args.force)

        # ---- Step 4: INTERNAL etf_contribution step --------------------
        # Aggregate stats.index_exts.total_etf_trading_amount to the
        # industry level -> analysis.industry_etf_contribution. Reuses
        # this same connection. See etf_contribution.py for the full
        # pipeline. Exits gracefully if index_exts has no non-NULL ETF
        # amounts.
        await run_etf_contribution(conn, read_conn=read_conn,
                                   target_dates=target_dates,
                                   force=args.force)

        # ---- Step 5: INTERNAL hypes_and_drains step --------------------
        # Pre-compute top-5 (HYPE) + bottom-5 (DRAIN) industries ranked by
        # attribution contribution to composite broad-market benchmarks
        # (MAIN=SS+SZ, INNOV=GEM+STAR) -> analysis.industry_hypes_and_drains.
        # Reuses this same connection. See hypes_and_drains.py. Depends on
        # step 3 (attributions, incl. the 120d column) being populated first.
        # Incremental: missing-date detection + a warm-up-scoped slice
        # (the former always-force recompute was the daily run's dominant
        # cost at ~18 min); force cascades from the parent — required
        # after a forced attributions rebuild changed historical values.
        # refresh_dates: the dates attributions wrote this run, so dates
        # whose rows were REPLACED (not only brand-new dates) are
        # re-ranked too.
        await run_hypes_and_drains(conn, read_conn=read_conn,
                                   force=args.force,
                                   refresh_dates=written)

        # ---- Step 6: INTERNAL stock-attribution step -------------------
        # Per-industry daily pct-change bucket counts ->
        # analysis.industry_stock_change_dist (the Stock Attribution audit
        # on the Market Beta page). Reuses this same connection. See
        # stock_attribution.py. Self-managing incremental: its source
        # calendar (stats.stock_basic_stats) is independent of the
        # cross_stats grid, so it detects its OWN missing dates (force
        # cascades from the parent).
        await run_stock_attribution(conn, read_conn=read_conn,
                                    force=args.force)


if __name__ == "__main__":
    MarketBetaAnalysis().execute()
