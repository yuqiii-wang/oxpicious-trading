"""CLI entry: ``python -m strategy.forecast_next_day``.

The ±kσ next-day scenario forecast (see the package docstring). Per
code: the trailing-20d σ of daily returns projects six next-day closes;
each scenario evaluates the active rule cells of the scenario-evaluable
families against the synthetic close and registers the fired signals
(the summary row + one row per fired cell) into
strategy.forecast_next_day.

Incremental by default: a code whose registered anchor already matches
its OHLCV horizon is skipped (reads filter on the target table's PK);
``--force`` purges the run's scope and regenerates. The AUTO-LINK
(strategy_link.StrategyFreshness) spawns the nightly strategy run
first when its latest active run is behind the bar horizon —
``--skip-strategy`` opts out (the tier ordering usually made it fresh
already).

SCOPE IS AN ARGUMENT (never a constant here): ``--sec-type`` (index by
default) x ``--codes`` — no ``--codes`` = the sec_type's FULL universe
(every code with a close row, resolved at run time: the nightly / dev
scope since 2026-11-29 — before, the module defaulted to the 10 study
indices); ``--codes test`` = the named test scope; ``--codes A B`` =
explicit codes (``_common.code_scope.CodeScope``).

The :class:`ForecastNextDayPipeline` entry class (a
:class:`StrategyPipeline` subclass) owns the runtime + connection
lifecycle; the per-code forecast is ``ForecastService``
(``strategy.forecast_next_day.sync``) — the one implementation, shared
with the singleton run's hook (``ForecastSyncRunner``, 2026-12-14). Bootstrap-first layout: the
runtime setup runs before this module's analysis-importing imports
(values/evaluation pull the analysis configs).
"""
from __future__ import annotations

import logging
from pathlib import Path

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST run before the analysis imports below (they pull
# pandas through the config/fetch modules; the hook patches first).
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from _common.code_scope import CodeScope  # noqa: E402
from strategy._common.constants import VALID_STRATEGY_SEC_TYPES  # noqa: E402
from strategy._common.fetch import validate_important_stock_codes  # noqa: E402
from strategy._common.strategy_base import StrategyPipeline  # noqa: E402
from strategy.forecast_next_day import (  # noqa: E402
    SKIPPED_FAMILIES,
)
from strategy.forecast_next_day.debt_forecast import (  # noqa: E402
    fetch_debt_curve_contexts,
)
from strategy.forecast_next_day.fetch import (  # noqa: E402
    ForecastFetch,
)
from strategy.forecast_next_day.strategy_link import StrategyFreshness  # noqa: E402
from strategy.forecast_next_day.sync import ForecastService  # noqa: E402

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]


class ForecastNextDayPipeline(StrategyPipeline):
    """``python -m strategy.forecast_next_day`` — the σ-ladder forecast
    register writer."""

    component = "forecast_next_day"
    title = "forecast_next_day"

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--sec-type", choices=VALID_STRATEGY_SEC_TYPES,
            default="index",
            help="The forecast's security class (index / etf / stock / debt).",
        )
        CodeScope.add_arg(parser)
        parser.add_argument(
            "--force", action="store_true",
            help="Purge the run's codes' rows and regenerate (default: "
                 "incremental — codes whose anchor is current are "
                 "skipped).",
        )
        parser.add_argument(
            "--skip-strategy", action="store_true",
            help="Skip the strategy-freshness self-spawn (the auto-link "
                 "that runs strategy.singleton_trading when the nightly "
                 "portfolio is behind the bar horizon).",
        )

    def apply_args(self) -> None:
        self.scope = CodeScope.parse(self.args.codes)
        self.sec_type = self.args.sec_type
        if self.sec_type == "stock" and self.scope.is_all:
            raise SystemExit(
                "stock forecast runs are enabled for important stocks "
                "(importance_rank <= 1) only — pass --codes important or "
                "explicit rank 0-1 stock codes"
            )

    def header_fields(self) -> dict:
        if self.sec_type == "debt":
            return {
                "sec_type": self.sec_type,
                "scope": self.scope.describe(),
                "families": "debt_rf_reject+debt_rf_touch+debt_rf_trendline_reject",
                "skipped": "—",
            }
        return {
            "sec_type": self.sec_type,
            "scope": self.scope.describe(),
            "families": "+".join(SCENARIO_FAMILIES),
            "skipped": "+".join(SKIPPED_FAMILIES),
        }

    async def _run_debt(self, fetch: ForecastFetch) -> None:
        conn = self.conn
        sec_label = "debt"

        codes = await self.scope.resolve(conn, sec_label)
        logger.info(
            "scope: %s — %d debt curve×tenor series",
            self.scope.describe(), len(codes),
        )
        if not codes:
            logger.warning("empty debt code scope — done")
            return

        contexts = await fetch_debt_curve_contexts(conn, codes)
        anchors = {
            code: ctx.anchor_date
            for code, ctx in contexts.items()
            if ctx.yields
        }
        if not anchors:
            logger.warning("no debt yield history for the run's codes — done")
            return

        # --force regenerates every anchored code (the service runs the
        # SCOPE purge — each code's whole forecast history — just before
        # it writes); the default skips the codes whose registered anchor
        # is already current.
        if self.args.force:
            existing: dict = {}
        else:
            existing = await fetch.fetch_existing_anchors(
                sec_label, sorted(anchors),
            )
        todo = [
            code for code in sorted(anchors)
            if existing.get(code) != anchors[code]
        ]
        logger.info(
            "anchors: %d debt series with data, %d to forecast (%d current, skipped)",
            len(anchors), len(todo), len(anchors) - len(todo),
        )
        if not todo:
            return

        freshness = StrategyFreshness(_REPO_ROOT)
        if not self.args.skip_strategy:
            await freshness.ensure_fresh(
                fetch, conn, sec_label,
                {code: anchors[code] for code in todo},
            )
        strategy_name = freshness.strategy_name(sec_label)

        summary = await ForecastService(conn).forecast_debt(
            sec_label, todo, contexts,
            {code: anchors[code] for code in todo},
            strategy_name, purge="scope" if self.args.force else None,
        )
        logger.info(
            "debt forecast registered: %d row(s) across %d series — %d "
            "scenarios (%d summary rows), %d fired signal(s) %s",
            summary["rows"], summary["codes"], summary["scenarios"],
            summary["scenarios"],
            summary["rows"] - summary["scenarios"],
            summary["fired"] or "—",
        )

    async def run(self) -> None:
        conn = self.conn
        fetch = ForecastFetch(conn)
        sec_label = self.sec_type
        if sec_label == "debt":
            await self._run_debt(fetch)
            return

        # 0. the run's scope — the PASSED code list (the sec_type's full
        # universe by default), resolved at run time
        codes = await self.scope.resolve(conn, sec_label)
        if sec_label == "stock":
            try:
                await validate_important_stock_codes(conn, codes)
            except ValueError as exc:
                logger.error("error: %s", exc)
                raise SystemExit(2) from None
        logger.info("scope: %s — %d %s code(s) with a close row",
                    self.scope.describe(), len(codes), sec_label)
        if not codes:
            logger.warning("empty code scope — done")
            return

        # 1. the price ladders → the per-code anchors (the OHLCV horizon)
        closes_by_code = await fetch.fetch_closes(sec_label, codes)
        anchors = {
            code: dates[-1]
            for code, (dates, closes) in closes_by_code.items()
            if closes
        }
        if not anchors:
            logger.warning("no close history for the run's codes — done")
            return

        # 2. the incremental skip (or the --force purge + regenerate)
        # --force regenerates every anchored code (the service runs the
        # SCOPE purge — each code's whole forecast history — just before
        # it writes); the default skips the codes whose registered anchor
        # is already current.
        if self.args.force:
            existing: dict = {}
        else:
            existing = await fetch.fetch_existing_anchors(
                sec_label, sorted(anchors),
            )
        todo = [
            code for code in sorted(anchors)
            if existing.get(code) != anchors[code]
        ]
        logger.info(
            "anchors: %d code(s) with data, %d to forecast "
            "(%d current, skipped)",
            len(anchors), len(todo), len(anchors) - len(todo),
        )
        if not todo:
            return

        # 3. THE AUTO-LINK — the strategy-freshness self-spawn (the
        # trigger reading applies to a current position state)
        freshness = StrategyFreshness(_REPO_ROOT)
        if not self.args.skip_strategy:
            await freshness.ensure_fresh(
                fetch, conn, sec_label,
                {code: anchors[code] for code in todo},
            )
        strategy_name = freshness.strategy_name(sec_label)

        # 4-7. the per-run reads, the σ ladder + scenario evaluation per
        # code, and the register write — the ONE implementation
        # (ForecastService), shared with the singleton run's hook
        summary = await ForecastService(conn).forecast_equity(
            sec_label, todo, closes_by_code,
            {code: anchors[code] for code in todo},
            strategy_name, purge="scope" if self.args.force else None,
        )
        logger.info(
            "forecast registered: %d row(s) across %d code(s) — %d "
            "scenarios (%d summary rows), %d fired signal(s) %s; "
            "not-evaluable families skipped: %s",
            summary["rows"], summary["codes"], summary["scenarios"],
            summary["scenarios"],
            summary["rows"] - summary["scenarios"],
            summary["fired"] or "—",
            ", ".join(SKIPPED_FAMILIES),
        )

if __name__ == "__main__":
    ForecastNextDayPipeline().execute()
