"""Entry point for strategy.portfolio.

Run via ``python -m strategy.portfolio``.

The Portfolio tab's data sync (see the package docstring): classifies the
singleton universe into the 4-category Portfolio scope
(``strategy.portfolio_classification``) and refreshes every ACTIVE
baseline run's performance rows (``strategy.portfolio_performance``).
The same sync runs INSIDE every ``strategy.singleton_trading`` invocation
(``PortfolioSyncRunner.sync_after_run``); this standalone entry exists for
operator backfills and re-classifications (--force re-computes everything,
bypassing the once-per-day classification guard).

Scope is a PASSED argument, never a constant (``_common.code_scope.
CodeScope``): no ``--codes`` = the full data-driven universe per sec_type
(all indices + ETFs, the important stock codes + the codes holding an
active baseline run, every ChinaBond curve x tenor); ``--codes test`` =
the named test scope (index); ``--codes A B`` = explicit codes.
``--sec-type`` narrows the run to one universe (default: all four).
``--mode`` selects the portfolio mode (static.label_dim
'portfolio_mode' — singleton only today; pairs / multi reserved).
"""
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

import argparse
import time

from _common.code_scope import CodeScope
from _common.log_setup import setup_logging
from strategy._common.strategy_base import StrategyPipeline
from strategy.portfolio import (
    ALL_SEC_TYPES,
    CLASSIFY_PARAMS,
    MODE_CODES,
    MODE_SINGLETON,
    PortfolioSyncRunner,
)

logger = setup_logging("portfolio")


class PortfolioSyncStrategy(StrategyPipeline):
    """``python -m strategy.portfolio`` — the Portfolio tab's sync."""

    title = ("PORTFOLIO SYNC — 4-category classification + performance "
             "of the singleton universe")
    component = "portfolio"

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument(
            "--sec-type", nargs="+",
            choices=list(ALL_SEC_TYPES), default=list(ALL_SEC_TYPES),
            help="universe(s) to sync (default: all four)")
        parser.add_argument(
            "--mode", choices=list(MODE_CODES), default="singleton",
            help="portfolio mode (singleton only today; pairs/multi reserved)")
        parser.add_argument("--force", action="store_true",
                            help="re-classify even when already current today")
        self.add_archive_arg(parser)
        CodeScope.add_arg(parser)

    def apply_args(self) -> None:
        self.scope = CodeScope.parse(self.args.codes)
        self.mode = MODE_CODES[self.args.mode]

    def header_fields(self) -> dict:
        return {
            "tables": ("strategy.portfolio_classification, "
                       "strategy.portfolio_performance"),
            "scope": self.scope.describe(),
            "mode": (f"mode={self.args.mode} "
                     + ("FORCE (re-classify + full performance refresh)"
                        if self.args.force else "daily-guarded")),
        }

    async def run(self) -> None:
        t0 = time.time()
        sec_types = tuple(self.args.sec_type)
        if self.args.archive:
            # --archive is a DECLARED NO-OP here (user-directed
            # 2026-12-16: declare on every task; no-op with the reason
            # where the compare cannot decide anything). The sync has no
            # comparable history ledger: portfolio_classification is ONE
            # row per (mode, sec_type, code) — the CURRENT state, its
            # once-per-day guard is same-day bookkeeping — and
            # portfolio_performance is one row per (mode, sec_type,
            # code, strategy_name) refreshed from strategy_identity /
            # strategy_results, which ARE the target's own substrate,
            # not an upstream dataset. There is no dated source-of-record
            # to compare keys against (the full refresh below already
            # rebuilds every target row from that substrate each run).
            logger.info(
                "[archive] not applicable: the portfolio targets are "
                "current-state snapshots keyed (mode, sec_type, code) "
                "over same-day bookkeeping — no dated history ledger to "
                "compare; running the plain sync")
        logger.info("=" * 78)
        logger.info("  PORTFOLIO SYNC  (%s)  sec_types=%s  scope=%s",
                    "FORCE" if self.args.force else "guarded",
                    ",".join(sec_types), self.scope.describe())
        logger.info("=" * 78)

        codes_by_st: dict[str, list[str]] = {}
        if self.scope.is_narrowed:
            for st in sec_types:
                codes_by_st[st] = await self.scope.resolve(self.conn, st)

        runner = PortfolioSyncRunner(
            self.conn, params=CLASSIFY_PARAMS, mode=self.mode)
        result = await runner.sync(
            sec_types=sec_types, codes_by_st=codes_by_st,
            force=self.args.force,
        )
        logger.info("[done] classified=%s performance=%s row(s) (%.1fs).",
                    result["classified"], result["performance"],
                    time.time() - t0)


if __name__ == "__main__":
    PortfolioSyncStrategy().execute()
