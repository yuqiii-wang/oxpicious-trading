"""Kernel — the convolution-kernel signal combination for MIXED runs.

Public facade for the collector / portfolio / CLI seams. Submodule
segregation (hard boundaries):

- ``config``            schema + defaults + coercion + sourcing
                        precedence (pydantic only — this facade stays
                        pandas-free: ``python -m
                        strategy.factors_and_algos._kernel.train``
                        executes it BEFORE the trainer's cudf bootstrap)
- ``data_definitions``  closed vocabularies (kernel weight levels,
                        history lags, the today kernels + today-only
                        families, blend-state + stage codes)
- ``sources``           WHICH valuation / risk curve the today kernels
                        read, per scope (pydantic only)
- ``fetch``             the source curves' DB read + the as-of carry
                        (imports pandas — import the submodule directly)
- ``position``          the position kernel's rolling position state
                        (imports pandas — import the submodule directly)
- ``pipeline``          the ONLY orchestrator (the gate / history /
                        amplify / nullify blend + the today kernels'
                        tilt — imports pandas)
- ``train``             the kernel trainer (the HIERARCHICAL staged
                        coordinate sweep — gate → history → amplify →
                        today — + OOS gate; the UI "Train Model" entry
                        point)

THE KERNELS ARE THE PARAM (2026-12-12, user-directed): one gate kernel
(today, sized to the families) + five history 1-D kernels (t-1..t-5) +
the amplification factor. Only an active gate triggers an action; an
agreeing history amplifies it, a disagreeing gate nullifies the
history. THE TODAY KERNELS (2026-12-13, user-directed "only Today"):
valuation, risk and position scale that decision's confidence at today
only — inert at weight 0, the default. The custom rules ride the gate
and never the history. The former weight-matrix comb stack and the
Optuna trainer are REMOVED.
"""
from strategy.factors_and_algos._kernel.config import (
    DEFAULT_KERNEL,
    PARAMS_VERSION,
    PARAMS_VERSION_NO_TODAY,
    KernelParams,
    LagKernelCfg,
    PositionKernelCfg,
    RiskKernelCfg,
    ValuationKernelCfg,
    coerce_kernel,
    resolve_kernel,
)
from strategy.factors_and_algos._kernel.data_definitions import (
    AMPLIFY_LEVELS,
    DEFAULT_POSITION_WINDOW,
    FULL_LOT,
    HISTORY_LAGS,
    KERNEL_WEIGHT_LEVELS,
    LEVEL_EPS,
    STAGE_AMPLIFY,
    STAGE_BASELINE,
    STAGE_GATE,
    STAGE_HISTORY,
    STAGE_TODAY,
    STALE_BARS,
    STATE_AMPLIFY,
    STATE_GATE,
    STATE_INACTIVE,
    STATE_NULLIFY,
    TODAY_KERNELS,
    TODAY_ONLY_FAMILIES,
)
from strategy.factors_and_algos._kernel.sources import (
    DEFAULT_RISK_SUB_TYPE,
    DEFAULT_RISK_TYPE,
    DEFAULT_VALUATION_TYPE,
    HIGH_IS_CHEAP,
    KernelSources,
)

__all__ = [
    "AMPLIFY_LEVELS",
    "DEFAULT_KERNEL",
    "DEFAULT_POSITION_WINDOW",
    "DEFAULT_RISK_SUB_TYPE",
    "DEFAULT_RISK_TYPE",
    "DEFAULT_VALUATION_TYPE",
    "FULL_LOT",
    "HIGH_IS_CHEAP",
    "HISTORY_LAGS",
    "KERNEL_WEIGHT_LEVELS",
    "LEVEL_EPS",
    "PARAMS_VERSION",
    "PARAMS_VERSION_NO_TODAY",
    "STAGE_AMPLIFY",
    "STAGE_BASELINE",
    "STAGE_GATE",
    "STAGE_HISTORY",
    "STAGE_TODAY",
    "STALE_BARS",
    "STATE_AMPLIFY",
    "STATE_GATE",
    "STATE_INACTIVE",
    "STATE_NULLIFY",
    "TODAY_KERNELS",
    "TODAY_ONLY_FAMILIES",
    "KernelParams",
    "KernelSources",
    "LagKernelCfg",
    "PositionKernelCfg",
    "RiskKernelCfg",
    "ValuationKernelCfg",
    "coerce_kernel",
    "resolve_kernel",
]
