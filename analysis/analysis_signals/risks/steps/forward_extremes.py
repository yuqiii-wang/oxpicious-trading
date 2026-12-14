"""The Risks FORECAST step (analysis.analysis_signals.risks.steps.
forward_extremes) — subclasses valuation's shared ForwardExtremesStep
overriding only the closed-vocabulary label maps and type column names
so the GPU rolling + host suffix-scan / first-arrival numpy core stays
single-sourced with zero forks."""
from __future__ import annotations

import pandas as pd

from _common.labels import (
    RISK_HORIZON_CODE,
    RISK_SIDE_CODE,
    RISK_SUB_TYPE_CODE,
    RISK_TARGET_CODE,
)
from analysis.analysis_signals.risks.rules import RiskRule
from analysis.analysis_signals.valuation.steps.forward_extremes import (
    COUNT_MEASURE_COLUMNS,
    MEASURE_COLUMNS,
    ForwardExtremesStep,
)

__all__ = [
    "COUNT_MEASURE_COLUMNS",
    "MEASURE_COLUMNS",
    "RisksForwardExtremesStep",
]


class RisksForwardExtremesStep(ForwardExtremesStep):
    """ForwardExtremesStep re-stamped for the Signals Risks vocabulary
    (risk_type / risk_sub_type / risk_horizon / risk_side /
    risk_target)."""

    TYPE_COLUMN = "risk_type"
    SUB_TYPE_COLUMN = "risk_sub_type"
    SUB_TYPE_CODE_MAP = RISK_SUB_TYPE_CODE
    HORIZON_CODE_MAP = RISK_HORIZON_CODE
    SIDE_CODE_MAP = RISK_SIDE_CODE
    TARGET_CODE_MAP = RISK_TARGET_CODE

    def __init__(self, rule: RiskRule, frame: pd.DataFrame, *,
                 sec_type_code: int, risk_type_code: int,
                 underlying: pd.DataFrame | None = None) -> None:
        super().__init__(
            rule, frame,  # type: ignore[arg-type]
            sec_type_code=sec_type_code,
            valuation_type_code=risk_type_code,
            underlying=underlying,
        )
