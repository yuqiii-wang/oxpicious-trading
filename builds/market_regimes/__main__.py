"""Entry point for ``python -m builds.market_regimes``.

Thin CLI wrapper around :class:`MarketRegimesRunner.run_build` (runner.py). Populates
stats.market_regimes: one row per (sec_type, code, TRADING date) —
the DAILY 4-state market-regime label (calm / hot / panic / quiet)
every downstream consumer splits by (forecast bucket axes, signal
strategies / history rows, live rows, the UI regime shading) — and
materializes the derived stats.market_regime_spans shading table
(contiguous same-regime runs; the /api/analysis/market-regimes
endpoint's row-read source). REPLACES ``builds.market_hypes`` (the
boolean episode detector).

Rebuild semantics. The DEFAULT run is INCREMENTAL (incremental.py): each
code's rows are recomputed from a warm-start window of its own history
(the detector is causal, so rows from the window's INC_HIST_ROWS-th row
on are bit-identical to a full recompute) and only the missing rows are
written. The stored rows of that exact region are audited against the
recompute every run — a code whose rows no longer reproduce (ETF
adj_close back-adjustments DO rewrite history, as do source corrections
and calibration changes) is rebuilt WHOLE from its FULL history; codes
outside the active universe are purged. So a history rewrite costs the
affected codes, never the table. --force (and --code) takes the WHOLESALE
path instead: every requested sec_type's rows recomputed from the FULL
per-code history, --force additionally truncating both tables upfront
(full-universe force only).

Usage:
  python -m builds.market_regimes                   incremental, all sec_types
  python -m builds.market_regimes --sec-type index  incremental, one sec_type
  python -m builds.market_regimes --code 159673.SZ  wholesale rebuild one security
  python -m builds.market_regimes --force           truncate + full recompute
  python -m builds.market_regimes --archive         full source-vs-DB repair

With --archive (user-directed 2026-12-16, _common.archive_compare): per
sec_type, the regime source view's (date, code) keys are compared
against stats.market_regimes over the FULL history and the plan's
affected codes are rebuilt WHOLE from their full history (the drift
audit's mismatch set is replaced by the plan's set; the affected codes'
rows in BOTH tables are replaced, everything else — including db-only
rows — is untouched, never purged). Mutually exclusive with --force
(validated centrally) and --code.

Prerequisite: stats.{etf,index,stock}_{identity,basic_stats} +
{etf,stock}_liquidity_margin (+ stats.etf_adjustment) and the industry
composite stats.industry_basic_stats (pool_size = 3 'all' slice)
populated by the builds; then re-run analysis.analysis_forecasts /
analysis_signals to re-emit the regime-split rows.

The :class:`MarketRegimesBuild` entry class (a :class:`DataBuild`
subclass) owns the runtime lifecycle + the DB connection/pool lifecycle
(the market_hypes entry precedent). The runner / compute modules are
imported lazily (they import pandas — the cudf.pandas hook must be
installed first).
"""
from __future__ import annotations

import sys

from _common.data_build import DataBuild


class MarketRegimesBuild(DataBuild):
    """``python -m builds.market_regimes`` — lifecycle + delegation."""

    title = "BUILD MARKET REGIMES (ETF + INDEX + STOCK + INDUSTRY)"
    component = "market_regimes"
    max_concurrent: int = 20

    def add_arguments(self, parser) -> None:
        # Safe heavy import: add_arguments runs after bootstrap_runtime()
        # inside execute() (post pre_check/activate).
        from builds.market_regimes.config import SEC_TYPES

        self.sec_types = tuple(SEC_TYPES)
        self.add_force_arg(parser)
        # --archive (user-directed 2026-12-16): the repair run mode — its
        # --force conflict is validated centrally in DataPipeline.parse_argv.
        self.add_archive_arg(parser)
        parser.add_argument(
            "--sec-type", choices=SEC_TYPES, default=None,
            help="Rebuild only this sec_type (for testing). Default: all.",
        )
        self.add_max_concurrent_arg(parser)
        parser.add_argument(
            "--code", default=None,
            help="Rebuild the daily states of this single security only "
                 "(bypasses the active-universe pre-filter). Mutually "
                 "exclusive with --force.",
        )

    def apply_args(self) -> None:
        if self.args.code and self.args.force:
            print("ERROR: --code and --force are mutually exclusive.")
            sys.exit(2)
        if self.args.code and self.args.archive:
            print("ERROR: --code and --archive are mutually exclusive "
                  "(--code is already a targeted rebuild).")
            sys.exit(2)
        self.max_concurrent = max(1, self.args.max_concurrent)

    def header_fields(self) -> dict:
        from builds.market_regimes import SPANS_TABLE, TABLE

        sec_types = self.resolve_sec_types()
        return {
            "table": TABLE,
            "derived": SPANS_TABLE,
            "sec_types": ", ".join(sec_types),
            "mode": (
                f"SINGLE-CODE {self.args.code} (wholesale rebuild of this security)"
                if self.args.code else
                "FORCE (truncate + full recompute)" if self.args.force
                else "ARCHIVE (full source-vs-DB comparison)" if self.args.archive
                else "incremental (warm-start + per-code drift audit)"
            ),
        }

    async def run(self) -> None:
        from builds.market_regimes import MarketRegimesRunner

        conn = await self.open_conn()
        pool = await self.open_pool(max_size=self.max_concurrent)
        try:
            runner = MarketRegimesRunner(conn)
            await runner.run_build(
                force=self.args.force,
                sec_types=self.resolve_sec_types(),
                code_filter=self.args.code,
                max_concurrent=self.max_concurrent,
                pool=pool,
                archive=self.args.archive,
            )
        finally:
            await self.close_conn(conn)
            await self.close_pool(pool)


if __name__ == "__main__":
    MarketRegimesBuild().execute()
