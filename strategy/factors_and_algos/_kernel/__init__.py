"""Kernel — the convolution-kernel signal combination for MIXED runs.

Public facade for the collector / portfolio / CLI seams. Submodule
segregation (hard boundaries):

- ``config``            schema + defaults + coercion + sourcing
                        precedence (pydantic only — this facade stays
                        pandas-free: ``python -m
                        strategy.factors_and_algos._kernel.train``
                        executes it BEFORE the trainer's cudf bootstrap)
- ``data_definitions``  closed vocabularies (the signals' nine-step gate
                        weight levels, the other kernel weights' levels,
                        the history's lag days + descriptors + sides, the
                        continuous kernel families + today-only families,
                        blend-state + stage codes, the signal
                        normalization's column + band floor)
- ``sources``           the continuous kernels' DIM registry — every dim
                        a rule: which curve / series each dim reads, its
                        sign and the scopes it publishes for (pydantic
                        / pandas free)
- ``fetch``             the curve dims' DB read + the as-of carry
                        (imports pandas — import the submodule directly)
- ``normalize``         the SIGNAL NORMALIZATION — the kernels' input
                        stage: each family's events sized by their
                        recorded confidence's own-history rank at fetch
                        time (imports pandas — import the submodule
                        directly)
- ``continuous``        the three CONTINUOUS kernels — the valuation,
                        risk and position RULE KINDS, one kernel per dim
                        (imports pandas — import the submodule directly)
- ``position``          the position kernel's rolling position state
                        (imports pandas — import the submodule directly)
- ``pipeline``          the ONLY orchestrator (the gate / history
                        descriptor tensor / amplify / nullify blend + the
                        continuous dims' tilt — imports pandas)
- ``train``             the kernel trainer (the HIERARCHICAL staged
                        coordinate sweep — gate → history → scaling — +
                        test gate; the UI "Train Model" entry point)

THE KERNELS ARE THE PARAM (2026-12-12, user-directed). Two KINDS (2026-
12-14, user-directed "only custom and short term movs signals have
actions, the valuation, risk and position three kernels are designed to
process continuous data"):

- EVENT kernels over the signals' sparse events — the only ACTION
  sources: one gate kernel (today, sized to the families — the custom
  rules + the Short-Term Movs families, each weighted within the
  nine-step vocabulary 0 / 0.25 / 0.5 / 0.75 / 1 / 1.25 / 1.5 / 1.75 /
  2, user-directed 2026-12-14) and the history kernel's DESCRIPTOR
  TENSOR (t-1..t-10 × descriptor × side: ``any`` / ``count`` / ``total``
  / ``mean`` / ``max`` — 2026-12-15, user-directed "need add dim such as
  signal count, total confidence, etc, and let extend to 10d history";
  it was the t-1..t-5 × buy / sell day-potential matrix).
  Only an active gate triggers an action; an agreeing history amplifies
  it, a disagreeing gate nullifies the history. The custom rules ride
  the gate and never a day's readings.
- CONTINUOUS kernels over dense daily series (2026-12-13, user-directed
  "only Today"; every dim a rule since 2026-12-14 — user-directed
  "every dim is mapped to a rule, e.g., pe as a dim, pe ratio another
  dim"): each valuation curve, each risk curve and the position is its
  own dim with its own weight, scaling a fired decision's confidence at
  today only — inert at weight 0, the default.

THE SIGNAL NORMALIZATION (2026-12-14, user-directed "for constituent
signals, before loading, let do normalization that signal need to
reference itself to normalize confidence so that all signal types have
the same weight from the beginning") is the kernels' INPUT stage:
each family's events are sized by their recorded confidence's
own-history percentile rank when they are fetched — before the strategy
run's blend and before the trainer's search — inside a band that keeps
every event firing alone (``normalize``, on by default; never a trained
param). The former weight-matrix comb stack and the Optuna trainer are
REMOVED.
"""
from strategy.factors_and_algos._kernel.config import (
    DEFAULT_KERNEL,
    PARAMS_VERSION,
    PARAMS_VERSION_NEUTRAL,
    PARAMS_VERSION_NO_TODAY,
    PARAMS_VERSION_TOTAL_ONLY,
    ContinuousDimCfg,
    HistoryDayCfg,
    KernelParams,
    NormalizeCfg,
    coerce_kernel,
    legacy_day_mean,
    resolve_kernel,
)
from strategy.factors_and_algos._kernel.data_definitions import (
    AMPLIFY_LEVELS,
    CONTINUOUS_KERNELS,
    DEFAULT_HISTORY_DESCRIPTOR,
    DEFAULT_NORMALIZE_FLOOR,
    DEFAULT_POSITION_WINDOW,
    EVIDENCE_DP,
    FULL_LOT,
    HISTORY_DESCRIPTORS,
    HISTORY_DESCRIPTOR_NAMES,
    HISTORY_LAGS,
    KERNEL_WEIGHT_LEVELS,
    LEVEL_EPS,
    NORMALIZED_CONF_COL,
    POTENTIAL_SIDES,
    RANK_COL_PREFIX,
    SCORE_COL_PREFIX,
    SEARCHED_HISTORY_DESCRIPTORS,
    SIGNAL_WEIGHT_LEVELS,
    STAGE_AMPLIFY,
    STAGE_BASELINE,
    STAGE_GATE,
    STAGE_HISTORY,
    STAGE_SCALING,
    STAGE_TODAY,
    STALE_BARS,
    STATE_AMPLIFY,
    STATE_GATE,
    STATE_INACTIVE,
    STATE_NULLIFY,
    TODAY_ONLY_FAMILIES,
    HistoryDescriptor,
)
from strategy.factors_and_algos._kernel.sources import (
    CONTINUOUS_DIMS,
    HIGH_IS_CHEAP,
    POSITION_DIM,
    ContinuousDimSpec,
    dim_of,
    dims_for,
)

__all__ = [
    "AMPLIFY_LEVELS",
    "CONTINUOUS_DIMS",
    "CONTINUOUS_KERNELS",
    "DEFAULT_HISTORY_DESCRIPTOR",
    "DEFAULT_KERNEL",
    "DEFAULT_NORMALIZE_FLOOR",
    "DEFAULT_POSITION_WINDOW",
    "EVIDENCE_DP",
    "FULL_LOT",
    "HIGH_IS_CHEAP",
    "HISTORY_DESCRIPTORS",
    "HISTORY_DESCRIPTOR_NAMES",
    "HISTORY_LAGS",
    "KERNEL_WEIGHT_LEVELS",
    "LEVEL_EPS",
    "NORMALIZED_CONF_COL",
    "PARAMS_VERSION",
    "PARAMS_VERSION_NEUTRAL",
    "PARAMS_VERSION_NO_TODAY",
    "PARAMS_VERSION_TOTAL_ONLY",
    "POSITION_DIM",
    "POTENTIAL_SIDES",
    "RANK_COL_PREFIX",
    "SCORE_COL_PREFIX",
    "SEARCHED_HISTORY_DESCRIPTORS",
    "SIGNAL_WEIGHT_LEVELS",
    "STAGE_AMPLIFY",
    "STAGE_BASELINE",
    "STAGE_GATE",
    "STAGE_HISTORY",
    "STAGE_SCALING",
    "STAGE_TODAY",
    "STALE_BARS",
    "STATE_AMPLIFY",
    "STATE_GATE",
    "STATE_INACTIVE",
    "STATE_NULLIFY",
    "TODAY_ONLY_FAMILIES",
    "ContinuousDimCfg",
    "ContinuousDimSpec",
    "HistoryDayCfg",
    "HistoryDescriptor",
    "KernelParams",
    "NormalizeCfg",
    "coerce_kernel",
    "dim_of",
    "dims_for",
    "legacy_day_mean",
    "resolve_kernel",
]
