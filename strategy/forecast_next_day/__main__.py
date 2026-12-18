"""CLI entry: ``python -m strategy.forecast_next_day``.

The ±kσ next-day SCENARIO DECISION (see the package docstring). Per
code: the trailing-20d σ of daily returns projects six next-day closes
and each scenario records what the NIGHTLY SINGLETON STRATEGY would
decide under it — the strategy's own signal path (the picked-up family
events of the synthetic day → the kernel blend with the code's resolved
kernels → the engine's execution gate), with the constituent factors
and the model config it was made under — into strategy.forecast_next_day.

This is the standalone pass — the nightly tier's safety-net pass and
the Strategy → Forecast page's Run Forecast button. The primary writer
is the singleton run's own tail hook (``sync.ForecastSyncRunner``):
every ``strategy.singleton_trading`` run of the nightly portfolio
decides its scope's scenarios right after its risks. Both drive the ONE
``ForecastService``.

Incremental by default: a code whose registered anchor IS its current
anchor and whose decision rows were made under the code's current model
config is skipped (a new bar, a legacy row or a retrain re-forecasts
it); ``--force`` purges the run's scope and regenerates.

ARCHIVE MODE (2026-12-16, user-directed; default off) — ``--archive``
compares the source-of-record frontier (the gate families' event dates
in ``analysis_signals.history_signals``) against the registered anchors
in ``strategy.forecast_next_day`` (``strategy.forecast_next_day
.archive``) and defeats the anchor-current skip for exactly the plan's
stale codes. Db-only registered anchors are reported, never deleted.
Mutually exclusive with ``--force`` (exit 2).

SCOPE IS AN ARGUMENT (never a constant here): ``--sec-type`` (index by
default) x ``--codes`` — no ``--codes`` = the sec_type's FULL universe
(every code with a close row, resolved at run time: the nightly / dev
scope since 2026-11-29); ``--codes test`` = the named test scope;
``--codes A B`` = explicit codes (``_common.code_scope.CodeScope``).

The :class:`ForecastNextDayPipeline` entry class (a
:class:`StrategyPipeline` subclass) owns the runtime + connection
lifecycle. Bootstrap-first layout: the runtime setup runs before this
module's analysis-importing imports (the forecast service pulls the
strategy collector and the analysis configs).
"""
from __future__ import annotations

import logging
from pathlib import Path

# Runtime bootstrap — pre-check → silence warnings → cudf.pandas hook →
# UTF-8 stdout. MUST run before the strategy imports below (they pull
# pandas through the collector; the hook patches first).
from _common.data_pipeline import bootstrap_runtime

bootstrap_runtime()

from _common.code_scope import CodeScope  # noqa: E402
from strategy._common.constants import VALID_STRATEGY_SEC_TYPES  # noqa: E402
from strategy._common.fetch import validate_important_stock_codes  # noqa: E402
from strategy._common.strategy_base import StrategyPipeline  # noqa: E402
from strategy.forecast_next_day import (  # noqa: E402
    NIGHTLY_TIER_JSON,
    SKIPPED_FAMILIES,
)
from strategy.forecast_next_day.strategy_link import NightlyPortfolio  # noqa: E402
from strategy.forecast_next_day.sync import ForecastService  # noqa: E402

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]


class ForecastNextDayPipeline(StrategyPipeline):
    """``python -m strategy.forecast_next_day`` — the σ-ladder scenario
    decision register writer."""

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
                 "incremental — codes whose anchor is current under their "
                 "current model config are skipped).",
        )
        self.add_archive_arg(parser)

    def apply_args(self) -> None:
        self.scope = CodeScope.parse(self.args.codes)
        self.sec_type = self.args.sec_type
        self._portfolio = NightlyPortfolio(_REPO_ROOT)
        if not self._portfolio.has_nightly_step(self.sec_type):
            # A sec_type the nightly tier runs no mixed portfolio for
            # (etf — the tier's non-oracle singleton steps cover index /
            # stock / debt only). The forecast decides under that
            # portfolio, so there is no strategy decision to forecast:
            # exit with the actionable message instead of the unhandled
            # tier-link ValueError the header build used to raise
            # (2026-12-14 16:40 service_audit non-normal exit).
            raise SystemExit(
                f"{NIGHTLY_TIER_JSON} has no non-oracle "
                f"strategy.singleton_trading step for "
                f"sec_type={self.sec_type!r} — the forecast decides under "
                "the nightly portfolio, so this sec_type has no strategy "
                "decision to forecast; add the tier step (and mirror the "
                "Forecast page's runnable sec_types) before forecasting it"
            )
        if self.sec_type == "stock" and self.scope.is_all:
            raise SystemExit(
                "stock forecast runs are enabled for important stocks "
                "(importance_rank <= 1) and the user-curated watch list "
                "only — pass --codes important, --codes watch or explicit "
                "rank 0-1 stock codes"
            )

    def header_fields(self) -> dict:
        selection = list(self._portfolio.selection(self.sec_type))
        return {
            "sec_type": self.sec_type,
            "scope": self.scope.describe(),
            "mode": ("archive (source frontier vs registered anchors)"
                     if self.args.archive
                     else "FORCE (purge + regenerate)" if self.args.force
                     else "incremental (anchor-current codes skipped)"),
            "strategy": self._portfolio.strategy_name(self.sec_type),
            "evaluated": "+".join(f for f in selection
                                  if f not in SKIPPED_FAMILIES),
            "not evaluable": "+".join(
                f for f in selection if f in SKIPPED_FAMILIES) or "—",
        }

    async def run(self) -> None:
        conn = self.conn
        sec_type = self.sec_type

        # 0. the run's scope — the PASSED code list (the sec_type's full
        # universe by default), resolved at run time
        codes = await self.scope.resolve(conn, sec_type)
        # The watch-list scope bypasses the important-only validation: its
        # codes ARE the user's own curation (strategy.watch_list rows) —
        # a watched stock outside the importance ranks is exactly what
        # the reader asked to follow (2026-12-16, the daily watch-list
        # scope). Explicit codes and `important` keep the validation.
        if sec_type == "stock" and not self.scope.is_watch:
            try:
                await validate_important_stock_codes(conn, codes)
            except ValueError as exc:
                logger.error("error: %s", exc)
                raise SystemExit(2) from None
        logger.info("scope: %s — %d %s code(s) with a close row",
                    self.scope.describe(), len(codes), sec_type)
        if not codes:
            logger.warning("empty code scope — done")
            return

        # 1-4. the strategy's frames, the σ ladder + the synthetic day's
        # events, the real kernel blend + the engine gate, the register
        # write — the ONE implementation (ForecastService), shared with
        # the singleton run's hook
        #
        # --archive (2026-12-16, user-directed): the source-vs-target
        # frontier compare first — its stale codes defeat the
        # anchor-current skip for exactly those codes
        archive_codes: list = []
        if self.args.archive:
            from strategy.forecast_next_day.archive import ForecastArchivePlan

            archive_codes = await ForecastArchivePlan(
                conn, sec_type=sec_type,
                families=self._portfolio.selection(sec_type),
                codes=codes,
            ).run()

        stats = await ForecastService(
            conn, selection=self._portfolio.selection(sec_type),
        ).forecast(sec_type, codes, force=self.args.force,
                   archive_codes=archive_codes)
        logger.info(
            "forecast registered: %d row(s) across %d code(s) — %d "
            "scenario(s), %d decision(s) (%d buy / %d sell, %d gated), "
            "%d constituent event(s); %d current code(s) skipped; "
            "%d code(s) with the signals tier behind their anchor; "
            "not-evaluable families: %s",
            stats["rows"], stats["codes"], stats["scenarios"],
            stats["decisions"], stats["buy"], stats["sell"],
            stats["blocked_sells"], stats["events"], stats["skipped"],
            stats.get("lagging_inputs", 0),
            ", ".join(f for f in self._portfolio.selection(sec_type)
                      if f in SKIPPED_FAMILIES) or "—",
        )


if __name__ == "__main__":
    ForecastNextDayPipeline().execute()
