"""Kernel configuration — SCHEMA ONLY.

The pydantic payload carried inside ``algo_configs.params["kernel"]``
(and threaded through the collector's ``params`` dict). This module owns
the shape, the defaults, the tolerant coercion of stale/legacy rows, and
the config-sourcing precedence — nothing else. No pandas, no compute.

THE CONVOLUTION KERNELS ARE THE PARAM (2026-12-12, user-directed
redesign — the weight matrix / comb stack / Optuna trainer are REMOVED).
The signal combination for a MIXED run is:

  - ONE GATE KERNEL — a 1-D vector sized to the number of signal
    families, applied at t: ``gate_raw = Σ_f g_f·sig_f[t]``. The gate is
    the ONLY action source: a bar with no weighted gate signal triggers
    nothing.
  - FIVE HISTORY KERNELS — one 1-D vector per lag t-1 .. t-5 (the
    analysis tier's episode span), each sized to the families:
    ``hist_raw = Σ_lag Σ_f h_lag,f·sig_f[t-lag]``. The history may
    carry a value on any bar but NEVER triggers an action on its own.
    A TODAY-ONLY family (the custom rules, 2026-12-13) rides the gate
    and is never accumulated here.
  - THE AMPLIFICATION factor — when the gate fires AND the history
    score agrees with its side, the history convolution results
    amplify the gate: ``conf = clip(gate_raw + amplify·hist_raw,
    -100, 100)``; when the gate disagrees, it NULLIFIES the history
    and fires on its own weight (``conf = gate_raw``).
  - THREE TODAY KERNELS (2026-12-13, user-directed) — valuation, risk
    and position: each reads TODAY only and turns its own state into a
    signed TILT on that decision (positive = favours holding — a bigger
    BUY, a smaller SELL), scaled by its weight: a BUY is scaled by
    ``1 + tilt``, a SELL by ``1 - tilt``. They only ever SCALE a
    decision the gate already made — never trigger, never flip one.

The DEFAULT config is the NEUTRAL kernel — the gate at unit weight per
family (today's plain equal-weight blend), the history kernels OFF (no
lag weights), the today kernels inert (weight 0) — which reproduces the
former naive-matrix behavior exactly. A trained row overrides it
through :func:`resolve_kernel`.
"""
from __future__ import annotations

import json
import logging
import math
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator

from strategy.factors_and_algos._kernel.data_definitions import (
    DEFAULT_POSITION_WINDOW,
    HISTORY_LAGS,
    TODAY_KERNELS,
    TODAY_ONLY_FAMILIES,
)

logger = logging.getLogger(__name__)

#: Version tag stamped on params payloads that carry the ``kernel``
#: block. v8 (2026-12-13) = the kernel block may carry the TODAY-KERNEL
#: blocks (valuation / risk / position). A kernel whose today kernels are
#: all inert serializes WITHOUT those blocks and stamps v7 — byte-identical
#: to the pre-2026-12-13 payload, so an untrained portfolio's config
#: fingerprint is unchanged and its live run extends in place instead of
#: being superseded (:meth:`KernelParams.params_dump` /
#: :attr:`KernelParams.params_version`). v7 (2026-12-12) = the
#: convolution-kernel comb replaces the weight-matrix comb (v6 and
#: older): a former ``comb`` block in a stale trained row is IGNORED (the
#: row resolves to the default kernel with a logged warning — the matrix
#: setup is removed).
PARAMS_VERSION: int = 8

#: The version a payload WITHOUT a today-kernel block stamps — the v7
#: shape, unchanged (see :data:`PARAMS_VERSION`).
PARAMS_VERSION_NO_TODAY: int = 7


def _check_weight_map(weights: Dict[str, float], what: str) -> None:
    for family, value in weights.items():
        if not math.isfinite(value) or value < 0.0:
            raise ValueError(
                f"kernel {what} weight '{family}' = {value!r} must be a "
                "finite non-negative number"
            )


class LagKernelCfg(BaseModel):
    """One history 1-D kernel: its lag (t-``lag``) + per-family weights."""

    model_config = {"extra": "forbid"}

    lag: int = Field(ge=1, le=max(HISTORY_LAGS))
    weights: Dict[str, float] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_weights(self) -> "LagKernelCfg":
        _check_weight_map(self.weights, f"lag-{self.lag}")
        return self


class ValuationKernelCfg(BaseModel):
    """The VALUATION today kernel: how hard cheapness scales the decision.

    ``weight`` scales the cheapness score — the valuation curve's
    own-history percentile rank mapped to [-1, 1] (+1 = cheapest, -1 =
    dearest): cheap tilts towards buying and away from selling, dear the
    other way. ``valuation_type`` names the curve (a static.label_dim
    'valuation_type' code); None = the scope's default (the raw PE on
    the equity scopes, the policy-rate spread on debt).
    """

    model_config = {"extra": "forbid"}

    weight: float = Field(default=0.0, ge=0.0, allow_inf_nan=False)
    valuation_type: Optional[int] = Field(default=None, ge=0)


class RiskKernelCfg(BaseModel):
    """The RISK today kernel: how hard risk scales the decision.

    ``weight`` scales the risk score — the risk curve's own-history
    percentile rank mapped to [-1, 1] (+1 = the curve's risk end): high
    risk tilts away from buying and towards selling, low risk the other
    way. ``risk_type`` / ``risk_sub_type`` name the curve (static.
    label_dim 'risk_type' / 'risk_sub_type' codes); None = the scope's
    default (the roof/floor range position of the trailing year).
    """

    model_config = {"extra": "forbid"}

    weight: float = Field(default=0.0, ge=0.0, allow_inf_nan=False)
    risk_type: Optional[int] = Field(default=None, ge=0)
    risk_sub_type: Optional[int] = Field(default=None, ge=0)


class PositionKernelCfg(BaseModel):
    """The POSITION today kernel: how hard the held position scales the
    decision.

    ``weight`` scales the position level — the strategy's own held
    position (in lots) judged against its rolling reference and mapped
    to [-1, 1] (-1 = empty, +1 = full): a low position tilts towards
    buying and away from selling, a high one towards selling and away
    from buying. ``window`` is the rolling reference's length in bars
    (the standard year) — a convention, never searched.
    """

    model_config = {"extra": "forbid"}

    weight: float = Field(default=0.0, ge=0.0, allow_inf_nan=False)
    window: int = Field(default=DEFAULT_POSITION_WINDOW, ge=2)


class KernelParams(BaseModel):
    """The full kernel configuration payload — the gate kernel, the five
    history lag kernels, the amplification factor and the three today
    kernels.

    An EMPTY ``gate`` map is the naive gate (every family 1.0 — today's
    equal-weight blend). A NON-empty map defines every weight: a family
    it does not name is out of the gate (weight 0). An EMPTY ``history``
    list is the default (history OFF). A today kernel at weight 0 (the
    default) is inert."""

    model_config = {"extra": "forbid"}

    enabled: bool = True
    gate: Dict[str, float] = Field(default_factory=dict)
    history: List[LagKernelCfg] = Field(default_factory=list)
    amplify: float = Field(default=1.0, ge=0.0)
    valuation: ValuationKernelCfg = Field(default_factory=ValuationKernelCfg)
    risk: RiskKernelCfg = Field(default_factory=RiskKernelCfg)
    position: PositionKernelCfg = Field(default_factory=PositionKernelCfg)

    @model_validator(mode="after")
    def _check(self) -> "KernelParams":
        _check_weight_map(self.gate, "gate")
        lags = [k.lag for k in self.history]
        if len(set(lags)) != len(lags):
            raise ValueError(f"kernel history lags must be unique, got {lags}")
        return self

    # ------------------------------------------------------------------
    # Lookups
    # ------------------------------------------------------------------
    def gate_weights_of(self, families: List[str]) -> Dict[str, float]:
        """The per-family gate weights a blend applies.

        An empty gate map is the naive gate over the selection (every
        family 1.0). Otherwise the map defines every weight — a family
        it does not name is out of the gate (weight 0), logged once per
        call, never a crash.
        """
        if not self.gate:
            return {f: 1.0 for f in families}
        weights = {f: self.gate[f] for f in families if f in self.gate}
        missing = [f for f in families if f not in self.gate]
        if missing:
            logger.warning(
                "[kernel] gate names no weight for %s — weight 0",
                ", ".join(missing),
            )
            for f in missing:
                weights[f] = 0.0
        return weights

    def lag_weights_of(
        self, families: List[str],
    ) -> Dict[int, Dict[str, float]]:
        """``{lag: {family: weight}}`` over the history kernels that
        carry at least one non-zero weight (all-zero lags are dropped —
        the blend never shifts for them). A today-only family is never
        a lag input, whatever a stored row names."""
        accumulated = [f for f in families if f not in TODAY_ONLY_FAMILIES]
        out: Dict[int, Dict[str, float]] = {}
        for kernel in self.history:
            weights = {
                f: kernel.weights[f]
                for f in accumulated
                if kernel.weights.get(f, 0.0) != 0.0
            }
            if weights:
                out[kernel.lag] = weights
        return out

    def today_weights(self) -> Dict[str, float]:
        """``{today kernel: weight}`` for the three today kernels."""
        return {
            "valuation": self.valuation.weight,
            "risk": self.risk.weight,
            "position": self.position.weight,
        }

    def has_today_kernels(self) -> bool:
        """True when at least one today kernel carries weight (the blend
        takes its scaling path); False = the pre-2026-12-13 blend,
        bit-identical."""
        return any(w > 0.0 for w in self.today_weights().values())

    @classmethod
    def sources_probe(cls) -> "KernelParams":
        """A kernel with both SOURCE-reading today kernels switched on —
        what the trainer hands the collector so ONE fetch carries every
        curve its candidates may read (the collector fetches the
        valuation / risk curves only for a kernel that reads them). Its
        weights are never blended."""
        return cls(
            valuation=ValuationKernelCfg(weight=1.0),
            risk=RiskKernelCfg(weight=1.0),
        )

    # ------------------------------------------------------------------
    # The persisted shape
    # ------------------------------------------------------------------
    def params_dump(self) -> Dict[str, Any]:
        """The kernel as a run's params carry it (``params["kernel"]`` and
        a trained ``algo_configs`` row).

        A today kernel at weight 0 cannot act, so its block is LEFT OUT:
        an all-inert kernel serializes to exactly the v7 payload (same
        keys, same values) and a run's config fingerprint — the sha256
        of the resolved params — stays what it was before the today
        kernels landed. The full shape (:meth:`model_dump`) is for the
        ledger and the UI.
        """
        out: Dict[str, Any] = self.model_dump()
        for name in TODAY_KERNELS:
            if float(out[name]["weight"]) == 0.0:
                out.pop(name)
        return out

    @property
    def params_version(self) -> int:
        """The ``params_version`` a payload built by :meth:`params_dump`
        stamps: :data:`PARAMS_VERSION` when it carries a today-kernel
        block, :data:`PARAMS_VERSION_NO_TODAY` (the unchanged v7 shape)
        otherwise."""
        return (PARAMS_VERSION if self.has_today_kernels()
                else PARAMS_VERSION_NO_TODAY)


#: The standing default: the neutral kernel — the naive gate (today's
#: equal-weight blend), history OFF, amplification inert, the today
#: kernels inert. What an untrained portfolio runs; identical in
#: behavior to the former naive weight matrix. Named for the readers
#: that mean "the default" rather than "a config".
DEFAULT_KERNEL: KernelParams = KernelParams()


def _lenient_kernel(raw: Any) -> KernelParams:
    """Validate one kernel block, falling back to the default on any
    error (a stale row must never crash a load)."""
    if not isinstance(raw, dict):
        return KernelParams()
    try:
        return KernelParams.model_validate(raw)
    except Exception as exc:  # noqa: BLE001 — tolerate ANY stale shape
        logger.warning("[kernel] ignoring invalid kernel block (%s)", exc)
        return KernelParams()


def _lenient_kernel_lag(raw: Any) -> Optional[LagKernelCfg]:
    if not isinstance(raw, dict):
        return None
    try:
        return LagKernelCfg.model_validate(raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[kernel] ignoring invalid history kernel (%s)", exc)
        return None


def _lenient_kernel_part(raw: Any, model: type, what: str) -> BaseModel:
    """Validate one today-kernel block; anything invalid resolves to the
    INERT block (weight 0) — never the whole kernel, never a crash."""
    if not isinstance(raw, dict):
        return model()
    try:
        return model.model_validate(raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[kernel] ignoring invalid %s kernel (%s) — inert",
                       what, exc)
        return model()


def coerce_kernel(raw: Any) -> KernelParams:
    """Tolerantly build :class:`KernelParams` from a params-dict value.

    Accepts None / missing (→ the default config), a JSON string, or a
    dict. Unknown keys are dropped, an invalid block falls back to the
    default — never raises on a stale row. A pre-2026-12-13 block simply
    carries no today-kernel keys: they resolve inert.
    """
    if raw is None:
        return KernelParams()
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            logger.warning("[kernel] params['kernel'] is a non-JSON string; "
                           "using defaults")
            return KernelParams()
    if not isinstance(raw, dict):
        logger.warning("[kernel] params['kernel'] has unexpected type %s; "
                       "using defaults", type(raw).__name__)
        return KernelParams()
    fields: Dict[str, Any] = {}
    if isinstance(raw.get("enabled"), bool):
        fields["enabled"] = raw["enabled"]
    gate = raw.get("gate")
    if isinstance(gate, dict):
        fields["gate"] = gate
    history = raw.get("history")
    if isinstance(history, list):
        fields["history"] = [
            k for k in (_lenient_kernel_lag(item) for item in history)
            if k is not None
        ]
    amplify = raw.get("amplify")
    if isinstance(amplify, (int, float)) and math.isfinite(amplify) \
            and amplify >= 0.0:
        fields["amplify"] = float(amplify)
    fields["valuation"] = _lenient_kernel_part(
        raw.get("valuation"), ValuationKernelCfg, "valuation").model_dump()
    fields["risk"] = _lenient_kernel_part(
        raw.get("risk"), RiskKernelCfg, "risk").model_dump()
    fields["position"] = _lenient_kernel_part(
        raw.get("position"), PositionKernelCfg, "position").model_dump()
    try:
        return KernelParams.model_validate(fields)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[kernel] ignoring invalid kernel block (%s)", exc)
        return KernelParams()


def resolve_kernel(
    db_params: Optional[dict], cli_overrides: Optional[dict],
) -> KernelParams:
    """The ONE place the kernel sourcing precedence lives:

    default config (code) < DB row ``params["kernel"]`` < CLI overrides.

    ``db_params`` is the algo_configs row for the portfolio strategy_name
    (may be None / lack ``kernel`` — default rows, stale matrix rows).
    Overrides replace the config WHOLESALE (the ``kernel`` key is always
    written whole — the loader's merge is shallow by design).

    The DB layer is coerced tolerantly (a stored row is data, never an
    operator: a stale block — e.g. a former weight-matrix ``comb`` row —
    resolves to the default kernel with a logged warning instead of
    failing the run); CLI overrides stay strict — they were validated at
    startup.
    """
    merged = DEFAULT_KERNEL.model_dump()
    if isinstance(db_params, dict):
        stored = coerce_kernel(db_params.get("kernel"))
        merged.update(stored.model_dump())
    if cli_overrides:
        src = cli_overrides
        if isinstance(src, str):
            try:
                src = json.loads(src)
            except (TypeError, ValueError):
                logger.warning("[kernel] ignoring non-JSON override source")
                src = None
        if isinstance(src, dict):
            kernel_src = src.get("kernel", src)
            if isinstance(kernel_src, dict):
                # STRICT — the CLI validated this source at startup (the
                # DB layer above is the tolerant one).
                merged.update(
                    KernelParams.model_validate(kernel_src).model_dump())
    return KernelParams.model_validate(merged)


__all__ = [
    "PARAMS_VERSION",
    "PARAMS_VERSION_NO_TODAY",
    "DEFAULT_KERNEL",
    "KernelParams",
    "LagKernelCfg",
    "PositionKernelCfg",
    "RiskKernelCfg",
    "ValuationKernelCfg",
    "coerce_kernel",
    "resolve_kernel",
]
