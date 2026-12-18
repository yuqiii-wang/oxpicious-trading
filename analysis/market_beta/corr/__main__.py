"""Entry point for analysis.market_beta.corr — correlations ONLY.

Run via ``python -m analysis.market_beta.corr``.

The correlations step is NOT part of the default
``python -m analysis.market_beta`` pipeline (opt-in there via
``--with-corr``); this standalone entry point runs it in isolation:

  incremental (default):
    Detects POTENTIAL window END dates on the stats.industry_basic_stats
    calendar grid not yet covered by a computed window end in
    analysis.industry_correlations (find_missing_corr_window_ends) and
    (re)upserts only those windows. No truncate.

  --force:
    Truncates analysis.industry_correlations, then recomputes and
    inserts ALL rows (full history). Cannot be combined with --industry
    / --code (filtered runs must never truncate the whole table).

  --industry ID[,ID...] and/or --code CODE[,CODE...] (filtered mode):
    Recomputes ALL windows for the pairs among the given industries and
    UPSERTS them (no truncate). ``--industry`` takes industry_ids
    directly (e.g. BANKS,AI); ``--code`` takes member index codes
    (e.g. 000004,000005) which are resolved to their industry_ids via
    stats.sec_classification (type='index') and unioned with
    --industry. Driven by the UI refresh button on the Pairwise
    Correlation chart, so a small selection recomputes in seconds.

  --archive: the archive repair mode (user-directed 2026-12-16) — the
    write plan REMAINS the stride-window walk
    (find_missing_corr_window_ends): it already covers the FULL
    history — every potential window end on the source calendar vs
    the covered (non-NULL corr) ends — and the comparison's keys
    cannot replace it: the target's grain is (start_date, pair,
    pool_size) windows, COARSER than (industry, date) keys, and a
    window's coverage is a non-NULL corr over the exact window, not a
    stored key (the rendered comparison views would under-detect both
    ways). What archive adds is the db-only report: window-start
    dates stored OFF the stride grid are reported, never deleted. No
    truncate (--force is excluded with --archive). Composes with the
    filtered mode (the chosen industries' full recomputation is the
    superset).

The :class:`CorrAnalysis` entry class (a :class:`MarketBetaAnalysis`
subclass — inheritance mirrors the directory layout) owns the
runtime lifecycle + DB connection lifecycle; the
``--code → industry_ids`` resolution is the shared
``DataAnalysis.resolve_codes_to_industries`` (was duplicated here and in
analysis_composites). Bootstrap-first layout: the runtime setup runs
before this module's imports.
"""
from __future__ import annotations

from typing import Optional, Set

from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from _common.log_setup import setup_logging

from analysis.market_beta.__main__ import MarketBetaAnalysis

from analysis.market_beta.correlations import (
    run_correlations,
    find_missing_corr_window_ends,
    INTERVAL_DAYS,
    TABLE as CORRELATIONS_TABLE,
)

logger = setup_logging("corr")

BASELINE_TABLE = "stats.industry_basic_stats"


async def _report_corr_db_only(conn, read_conn) -> None:
    """--archive db-only report (user-directed 2026-12-16): window-start
    dates analysis.industry_correlations holds that are NOT grid starts
    of the stats.industry_basic_stats calendar (the stride grid the
    planner materializes; every other row's start lags it by design).
    REPORT ONLY — never deleted. Host-side set arithmetic over the
    small date lists (the planner's own style)."""
    cal = [r["date"] for r in await read_conn.fetch(
        "SELECT DISTINCT date FROM stats.industry_basic_stats "
        "WHERE aggregation_src = 3 AND date IS NOT NULL ORDER BY date")]
    grid_starts = {d for i, d in enumerate(cal)
                   if i % INTERVAL_DAYS == 0}
    stored = {r["start_date"] for r in await conn.fetch(
        f"SELECT DISTINCT start_date FROM {CORRELATIONS_TABLE} "
        "WHERE start_date IS NOT NULL")}
    db_only = sorted(stored - grid_starts)
    if db_only:
        logger.info(
            "    -> [archive] %s: %d window-start date(s) stored off "
            "the stride-%d grid (db-only, report-only): %s .. %s",
            CORRELATIONS_TABLE, len(db_only), INTERVAL_DAYS,
            db_only[0], db_only[-1])


def _parse_csv(raw: str) -> list[str]:
    return [s.strip() for s in raw.split(",") if s.strip()]


class CorrAnalysis(MarketBetaAnalysis):
    """``python -m analysis.market_beta.corr`` — correlations only."""

    title = ("ANALYZE INDUSTRY CORRELATIONS (standalone; source: "
             "stats.industry_basic_stats)")
    component = "corr"

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        self.add_archive_arg(parser)
        parser.add_argument(
            "--industry", default="", metavar="ID[,ID...]",
            help="Filtered mode: recompute + upsert ALL windows for the pairs "
                 "among these industry_ids (e.g. BANKS,AI). No truncate.",
        )
        parser.add_argument(
            "--code", default="", metavar="CODE[,CODE...]",
            help="Filtered mode: member index codes (e.g. 000004,000005) "
                 "resolved to industry_ids via stats.sec_classification and "
                 "unioned with --industry.",
        )

    def apply_args(self) -> None:
        self.industry_args = _parse_csv(self.args.industry)
        self.code_args = _parse_csv(self.args.code)
        if self.args.force and (self.industry_args or self.code_args):
            self.parser.error("--force cannot be combined with --industry/--code "
                              "(filtered runs never truncate the table)")

    def header_fields(self) -> dict:
        return {
            "source_table": BASELINE_TABLE,
            "mode": "FORCE (full recompute)" if self.args.force
                    else "FILTERED (chosen industries, recompute + upsert)"
                    if (self.industry_args or self.code_args)
                    else "archive (full source-vs-DB comparison)"
                    if self.args.archive
                    else "incremental (missing windows only)",
        }

    async def run(self) -> None:
        conn = self.conn

        if self.industry_args or self.code_args:
            # ---- Filtered mode: recompute + upsert chosen industries ----
            industry_ids: Optional[Set[str]] = set(self.industry_args)
            if self.code_args:
                resolved = await self.resolve_codes_to_industries(
                    self.code_args,
                )
                unmapped = sorted(
                    set(self.code_args)
                    - {
                        # SOURCE read (stats.sec_classification) — read conn.
                        r["code"] for r in await self.read_conn.fetch(
                            "SELECT code FROM stats.sec_classification "
                            "WHERE type = 'index' AND code = ANY($1)",
                            self.code_args,
                        )
                    }
                )
                if unmapped:
                    logger.warning(f"    -> WARNING: codes with no index "
                          f"classification (ignored): "
                          f"{', '.join(unmapped)}")
                industry_ids |= resolved
            logger.info(f"\n[0/1] Filtered mode: {len(industry_ids)} industries "
                  f"({', '.join(sorted(industry_ids))})")
            if len(industry_ids) < 2:
                logger.info("    -> fewer than 2 industries — no pairs to "
                      "compute; nothing to do.")
                return
            await run_correlations(conn, industry_ids=industry_ids)
        elif self.args.force:
            await run_correlations(conn, force=True)
        else:
            logger.info("\n[0/1] Detecting missing corr windows "
                  "(source: industry_basic_stats vs correlations)%s...",
                  ", archive mode" if self.args.archive else "")
            target_dates = await find_missing_corr_window_ends(conn)
            logger.info(f"    -> {len(target_dates)} corr windows missing from "
                  f"{CORRELATIONS_TABLE}")
            if self.args.archive:
                # --archive (user-directed 2026-12-16): the stride-window
                # walk above IS the full-history source-vs-DB plan (see
                # the module docstring — the comparison's keys cannot
                # replace it at the target's window grain); nothing
                # truncates and db-only window starts are reported,
                # never deleted.
                await _report_corr_db_only(conn, self.read_conn)
            if not target_dates:
                logger.info("    -> correlations are up to date; nothing to do.")
                return
            await run_correlations(conn, target_dates=target_dates)


if __name__ == "__main__":
    CorrAnalysis().execute()
