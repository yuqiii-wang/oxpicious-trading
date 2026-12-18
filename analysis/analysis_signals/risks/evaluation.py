"""The risks FORECAST HISTORY (analysis.analysis_signals.risks.evaluation)
— the pipeline's last data stage: the DATED FORECAST RUNS of the rules
in analysis_signals.risk_performance.

The SHARED DRIVER (2026-12-14, user-directed "refactor and simplify
analysis signals risks to reference valuation rules"): the scope ->
frame -> step -> write loop is valuation's
:class:`analysis.analysis_signals.valuation.evaluation.
ForecastEvaluationBase` — RisksEvaluation is the base's risks
configuration, overriding only the family hooks (the sub-type-grain
rule iterator, the exchange scope's underlying=None contract, the
RisksForwardExtremesStep stamp, the leveraged_end provenance key, the
stored-dates view's risk args). Structural twin of
analysis.analysis_signals.valuation.evaluation retired: every run
re-measures every month end of the PASSED scope on BOTH targets (0
curve = the balance curve; 1 underlying = the security's price
movement curve, no benchmark — reused from ValuationSources) and
upserts in place; stored dates that are no longer month ends of their
curve are dropped. ``--force`` purges the scope's rows first."""
from __future__ import annotations

import json
from collections.abc import Iterator, Sequence

import pandas as pd

from _common.labels import (
    RISK_SUB_TYPE_CODE,
    RISK_TARGET_CODE,
    RISK_TYPE_CODE,
)
from _common.log_setup import setup_logging
from _common.sql_views import render_sql_view

from analysis.analysis_signals.risks.fetch import RiskSources
from analysis.analysis_signals.risks.rules import (
    PERFORMANCE_TABLE,
    RiskRule,
    RisksRules,
    rule_of,
    rules_of,
)
from analysis.analysis_signals.risks.steps.forward_extremes import (
    RisksForwardExtremesStep,
)
from analysis.analysis_signals.valuation.evaluation import (
    ForecastEvaluationBase,
    ForecastRuleDocument,
    RuleTarget,
)

logger = setup_logging("risks")

#: The run table's primary key — the upsert's conflict target.
PERFORMANCE_PK = [
    "code", "sec_type", "risk_type", "risk_sub_type",
    "target", "horizon", "date",
]

#: The evaluation views' loader root (the stored-dates bookkeeping read).
_EVAL_VIEW_ROOT = "analysis/analysis_signals/risks/evaluation/"


def rule_params_of(rule: RiskRule, target_label: str) -> str:
    """The forecast definition in force, as the JSON text every run row
    of the rule carries (provenance of the measure) — per TARGET."""
    spec = rule.evaluation
    is_curve = target_label == "curve"
    return json.dumps(
        {"kind": spec.kind, "target": target_label,
         "benchmark": spec.benchmark if is_curve else None,
         "change_unit": (spec.change_unit if is_curve
                         else spec.underlying.change_unit),
         "stride": spec.stride,
         "horizons_rows": spec.horizons_rows, "zone_frac": spec.zone_frac,
         "min_rows": spec.min_rows,
         "leveraged_end": rule.reading.leveraged_end},
        ensure_ascii=False)


class RisksEvaluation(ForecastEvaluationBase):
    """Evaluates the run's PASSED scope and writes the dated forecast
    runs to analysis_signals.risk_performance — the shared base
    driver's risks configuration: SUB-TYPE-GRAIN rules (the curve grain
    IS the rule grain: every sub type of a type evaluates on its own
    curve + own runs), the exchange scope's no-underlying contract and
    the leveraged_end provenance key."""

    PERFORMANCE_TABLE = PERFORMANCE_TABLE
    PERFORMANCE_PK = PERFORMANCE_PK
    TYPE_COLUMN = "risk_type"
    SUB_TYPE_COLUMN = "risk_sub_type"
    EVAL_VIEW_ROOT = _EVAL_VIEW_ROOT
    TYPE_CODE_MAP = RISK_TYPE_CODE
    TARGET_CODE_MAP = RISK_TARGET_CODE
    FAMILY = "risks"

    def __init__(self, conn, sources: RiskSources) -> None:
        super().__init__(conn, sources)

    # -- the hooks -----------------------------------------------------------

    def _rule_targets(self, sec_type: str,
                      types: Sequence[str] | None) -> Iterator[RuleTarget]:
        for risk_type in RisksRules.types_of(sec_type):
            if types is not None and risk_type not in types:
                logger.info("[risks:eval:%s] %s not in --types — "
                            "skipping.", sec_type, risk_type)
                continue
            type_code = RISK_TYPE_CODE[risk_type]
            # the curve grain IS the rule grain (2026-12-12): every sub
            # type of the type evaluates on its own curve + own runs
            for sub_rule in rules_of(risk_type):
                sub_code = RISK_SUB_TYPE_CODE[sub_rule.risk_sub_type]
                rule = rule_of(risk_type, sub_rule.risk_sub_type)
                yield RuleTarget(
                    tag=(f"risks:eval:{sec_type}:{risk_type}:"
                         f"{rule.risk_sub_type}"),
                    type_label=risk_type, type_code=type_code,
                    rule=rule, sub_label=sub_rule.risk_sub_type,
                    sub_code=sub_code)

    async def _fetch_underlying(self, sec_type: str,
                                codes: Sequence[str] | None,
                                ) -> pd.DataFrame | None:
        # The EXCHANGE scope has no UNDERLYING movement curve — a venue
        # has no price (2026-12-12, the margin type back on exchange):
        # pass None so the shared step forecasts the CURVE target only
        # (its documented None contract), never a phantom venue price.
        if sec_type == "exchange":
            return None
        return await self._sources.fetch_underlying_levels(sec_type, codes)

    def _fetch_curve_frame(self, sec_type_code: int, type_code: int,
                           sub_code: int | None, codes: Sequence[str] | None,
                           conn) -> pd.DataFrame:
        return self._sources.fetch_evaluation_levels(
            sec_type_code, type_code, sub_code, codes, conn=conn)

    def _step(self, rule: ForecastRuleDocument, frame: pd.DataFrame, *,
              sec_type_code: int, type_code: int, sub_code: int | None,
              underlying: pd.DataFrame | None) -> RisksForwardExtremesStep:
        return RisksForwardExtremesStep(
            rule, frame,  # type: ignore[arg-type]
            sec_type_code=sec_type_code, risk_type_code=type_code,
            underlying=underlying)

    def _rule_params(self, rule: ForecastRuleDocument,
                     target_label: str) -> str:
        return rule_params_of(rule, target_label)  # type: ignore[arg-type]

    def _render_stored_dates(self, sec_type_code: int, type_code: int,
                             sub_code: int | None,
                             codes: Sequence[str] | None):
        return render_sql_view(
            _EVAL_VIEW_ROOT + "stored_dates", codes=list(codes or []),
            sec_type=sec_type_code, risk_type=type_code,
            risk_sub_type=sub_code)
