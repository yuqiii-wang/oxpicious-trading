"""Entry point for ``python -m builds.cross_stats``.

Thin CLI wrapper around :class:`CrossStatsRunner` / ``run_offset_backfill``
(runner.py). The pipeline logic lives in runner.py so it can ALSO be
called as an internal step of a downstream build (which passes its own
connection down — analysis.market_beta goes through the ``run_cross_stats``
delegating wrapper). Running this module standalone opens its own
connection, runs the pipeline, and closes it.

Populates stats.cross_stats (+ stats.cross_stats_dates):
  • PAIR grain (sec_type='index')  — pandas/cudf pipeline, chunked COPY.
  • INDUSTRY grain (sec_type='industry') — single INSERT...SELECT.

Usage:
  python -m builds.cross_stats            incremental (missing dates only)
  python -m builds.cross_stats --force    truncate + full recompute
  python -m builds.cross_stats --corr     corr-only upsert on stride-20
                                          grid dates (base cols untouched)
  python -m builds.cross_stats --backfill-offsets   one-off backfill
  python -m builds.cross_stats --archive  full source-vs-ledger repair
                                          (main run only; the plan's dates
                                          still pass the completeness gate)

Incremental writes a missing date only once its closes are complete
(runner._gate_target_dates), so the same evening's run holds that day
back — the CSIndex EOD lands the day after the SSE one — and writes it on
the next run. To rebuild a written date (e.g. its source completed late),
delete its row from stats.cross_stats_dates: the next run rewrites the
date in both grains.

Prerequisite (preflight gate exits(1) otherwise): stats.sec_composition
index holdings — run ``python -m builds.index`` first.

The :class:`CrossStatsBuild` entry class (a :class:`DataBuild` subclass)
owns the runtime lifecycle + per-branch DB connection lifecycle (timed
close — after heavy bulk writes the PostgreSQL server can be saturated
with WAL checkpoint I/O). Runner modules are imported lazily (they
import pandas — the cudf.pandas hook must be installed first).
"""
from __future__ import annotations

from _common.data_build import DataBuild
from _common.log_setup import setup_logging

logger = setup_logging("cross_stats")


class CrossStatsBuild(DataBuild):
    """``python -m builds.cross_stats`` — lifecycle + 3-branch dispatch."""

    component = "cross_stats"

    def add_arguments(self, parser) -> None:
        self.add_force_arg(parser)
        parser.add_argument(
            "--corr", action="store_true",
            help="Corr-only build: recompute corr_20d/60d/252d on stride-20 "
                 "grid dates and upsert them onto existing rows (the main run "
                 "writes rows with corr OFF by default).",
        )
        parser.add_argument(
            "--backfill-offsets", action="store_true",
            help="One-off: backfill code_price_with_benchmark_offset and its "
                 "amount-weighted variant onto EXISTING pair rows (deployments "
                 "created before the columns existed). New dates are covered "
                 "by the regular pipeline.",
        )
        # --archive (user-directed 2026-12-16): the repair run mode on the
        # MAIN pair+industry run — its --force conflict is validated
        # centrally in DataPipeline.parse_argv; the --corr/--backfill-offsets
        # conflict is guarded in run().
        self.add_archive_arg(parser)

    def header_fields(self) -> dict:
        from builds.cross_stats.config import TOP_N_NON_BROAD, TABLE

        if self.args.backfill_offsets:
            self.title = "BUILD CROSS STATS — OFFSET BACKFILL (existing pair rows)"
            return {
                "table": TABLE,
                "sec_types": "index",
                "mode": "backfill code_price_with_benchmark_offset(_by_weighted_amt)",
            }
        if self.args.corr:
            self.title = "BUILD CROSS STATS — CORR BUILD (stride-20 grid dates)"
            return {
                "table": TABLE,
                "sec_types": "index",
                "top_n_non_broad": f"{TOP_N_NON_BROAD}",
                "mode": "corr-only (upsert corr_20d/60d/252d on grid dates)",
            }
        self.title = "BUILD CROSS STATS (PAIR + INDUSTRY GRAIN)"
        return {
            "table": TABLE,
            "sec_types": "index, industry",
            "top_n_non_broad": f"{TOP_N_NON_BROAD}",
            "mode": ("FORCE (full recompute)" if self.args.force
                     else "ARCHIVE (full source-vs-ledger comparison)"
                     if self.args.archive
                     else "incremental (missing dates only)"),
        }

    async def run(self) -> None:
        from builds.cross_stats.runner import CrossStatsRunner, run_offset_backfill

        if self.args.archive and (self.args.corr or self.args.backfill_offsets):
            logger.error(
                "[ARG-ERROR] --archive applies to the MAIN pair+industry run "
                "only — it cannot combine with --corr / --backfill-offsets")
            raise SystemExit(2)

        conn = await self.open_conn()
        try:
            if self.args.backfill_offsets:
                await run_offset_backfill(conn)
            else:
                runner = CrossStatsRunner(conn)
                if self.args.corr:
                    await runner.run_corr_update()
                else:
                    await runner.run(force=self.args.force,
                                     archive=self.args.archive)
        finally:
            await self.close_conn(conn)


if __name__ == "__main__":
    CrossStatsBuild().execute()
