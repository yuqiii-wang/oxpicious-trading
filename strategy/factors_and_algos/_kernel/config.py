"""Kernel configuration — SCHEMA ONLY.

The pydantic payload carried inside ``algo_configs.params["kernel"]``
(and threaded through the collector's ``params`` dict). This module owns
the shape, the defaults, the tolerant coercion of stale/legacy rows, and
the config-sourcing precedence — nothing else. No pandas, no compute.

THE KERNELS ARE THE PARAM (2026-12-12, user-directed redesign — the
weight matrix / comb stack / Optuna trainer are REMOVED). Two KINDS of
kernel read two kinds of input (2026-12-14, user-directed "only custom
and short term movs signals have actions, the valuation, risk and
position three kernels are designed to process continuous data"):

EVENT KERNELS — over the signals' sparse events. Only these carry
ACTIONS:

  - ONE GATE KERNEL — a 1-D vector sized to the number of signal
    families (the custom rules + the Short-Term Movs families), applied
    at t: ``gate_raw = Σ_f g_f·sig_f[t] / Σ_f g_f``. The gate is the
    ONLY action source: a bar whose gate score stays under the dust
    threshold triggers nothing. A signal's weight moves within the
    nine-step vocabulary 0 / 0.25 / 0.5 / 0.75 / 1 / 1.25 / 1.5 / 1.75 /
    2 (2026-12-14, user-directed "should apply on custom and short term
    mov signals").
  - THE HISTORY KERNEL — the DESCRIPTOR TENSOR (2026-12-15, user-directed
    "The history potential design in singleton strategy is too naive,
    need add dim such as signal count, total confidence, etc, and let
    extend to 10d history"; it was the 5 x 2 DAY-POTENTIAL MATRIX of
    2026-12-14, user-directed "simplify the matrix ... aggregate them
    per day to as t-1, ..., t-5 a day buy/sell potential kernel matrix"):
    one cell per (lag day t-1 .. t-10 × descriptor × side) with a weight
    — how hard that day's BUY reading and its SELL reading count. A
    day's readings are the accumulated families' per-side measures the
    descriptor names (``any`` / ``count`` / ``total`` / ``mean`` /
    ``max`` — the registry is
    :mod:`strategy.factors_and_algos._kernel.data_definitions`; the
    custom rules are never accumulated — a today-only family is a day-0
    trigger). The history may carry a value on any bar but NEVER
    triggers an action on its own. Ten lag days x five descriptors x two
    sides = 100 cells a kernel may carry, whatever the family count (it
    was a weight per (lag, family) — 70 at 14 families — then the
    10-cell matrix); the trainer sweeps the ``count`` / ``total`` /
    ``max`` columns — 60 coordinates — since 2026-12-15 (user-directed
    "for history potential, let only do count, total, and max, remove
    other factors"; ``any`` / ``mean`` stay readable in a stored row).
  - THE AMPLIFICATION factor — when the gate fires AND the history
    score agrees with its side, the history amplifies the gate:
    ``conf = clip(gate_raw + amplify·hist_raw, -100, 100)``; when the
    gate disagrees, it NULLIFIES the history and fires on its own
    weight (``conf = gate_raw``).

CONTINUOUS KERNELS — over dense daily series. They only ever SCALE a
decision the gate already made — never trigger, never flip one. EVERY
DIM IS A RULE (2026-12-14, user-directed "refactor CONTINUOUS KERNELS
to that every dim is mapped to a rule, e.g., pe as a dim, pe ratio
another dim"; it was one valuation, one risk and one position kernel
since 2026-12-13, user-directed "only Today"): the three rule kinds —
valuation, risk, position — are applied per DIM, and ``continuous``
lists one :class:`ContinuousDimCfg` per dim with its own weight (0 =
inert). Each dim processes its own continuous series (a valuation
curve's own-history rank, a risk curve's own-history rank, the
strategy's own rolling position) at TODAY into a signed TILT (positive
= favours holding — a bigger BUY, a smaller SELL), scaled by its
weight: a BUY is scaled by ``1 + tilt``, a SELL by ``1 - tilt``. The
POSITION dim is the one-sided rule (2026-12-15, user-directed "Correct
position kernel" on the skill's Part 35 record): its tilt is
``weight × min(level, 0)`` — a book BELOW the middle of its rolling
range scales the BUY down and the SELL up, a heavy book adds nothing;
the level is read off the UN-SCALED walk
(:mod:`strategy.factors_and_algos._kernel.position`). It was
``-weight × level`` on both sides (2026-12-13), a rule the trainer's
Stage C never committed. The
registry of dims is :mod:`strategy.factors_and_algos._kernel.sources`;
a dim's weight moves within 0 / 0.5 / 1 / 2 (the loosened nine-step
vocabulary is the SIGNALS').

INPUT STAGE:

  - THE SIGNAL NORMALIZATION (2026-12-14, user-directed "for constituent
    signals, before loading, let do normalization that signal need to
    reference itself to normalize confidence so that all signal types
    have the same weight from the beginning") — run when the families'
    events are fetched (before the strategy run's blend and before the
    trainer's search): each event's size is its recorded confidence's
    own-history percentile rank within its family on its code, mapped
    onto a band above ``floor`` (:class:`NormalizeCfg`; the stage itself
    is :mod:`strategy.factors_and_algos._kernel.normalize`). It is not a
    trained param: the trainer never searches it, every candidate and
    every baseline reads the same normalized signals.

The DEFAULT config is the NEUTRAL kernel — the gate at unit weight per
family, the history OFF (no day rows), no continuous dim listed (all
inert), the normalization ON at its default floor. With the
normalization switched off it is the plain equal-weight blend over the
flat full-size replay and reproduces the former naive-matrix behavior
exactly. A trained row overrides it through :func:`resolve_kernel`.
"""
from __future__ import annotations

import json
import logging
import math
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, Field, field_validator, model_validator

from strategy.factors_and_algos._kernel.data_definitions import (
    DEFAULT_HISTORY_DESCRIPTOR,
    DEFAULT_NORMALIZE_FLOOR,
    DEFAULT_POSITION_WINDOW,
    HISTORY_DESCRIPTORS,
    HISTORY_DESCRIPTOR_NAMES,
    HISTORY_LAGS,
    RULE_DIM_FAMILIES,
    TODAY_ONLY_FAMILIES,
)
from strategy.factors_and_algos._kernel.gate_dims import (
    DIM_SEP,
    parse_gate_dim,
)
from strategy.factors_and_algos._kernel.sources import (
    POSITION_DIM,
    dims_for,
    legacy_risk_dim,
    legacy_valuation_dim,
)

logger = logging.getLogger(__name__)

#: The rules-only gate-map keys already reported as ignored this process
#: (a stored ``custom`` weight — the netted dim's removal; logged once).
_WARNED_RULES_ONLY: set = set()

#: Version tag stamped on params payloads that carry the ``kernel``
#: block. v12 (2026-12-15) = THE HISTORY DESCRIPTOR TENSOR — a history
#: row may name its descriptor (``desc``: ``any`` / ``count`` / ``total``
#: / ``mean`` / ``max``) and reach lag day t-10. A row that carries no
#: ``desc`` IS the ``total`` descriptor (the former day potential), and
#: a kernel whose rows are all ``total`` still dumps WITHOUT the key and
#: stamps v11 — so every trained kernel stored before this change keeps
#: its payload byte for byte (its run's fingerprint does not move). v11
#: (2026-12-14) = EVERY DIM IS A RULE — ``continuous`` is a list of
#: ``{name, weight}`` rows (one per dim, the registry's names) and
#: ``position_window`` the position dim's reference window; the former
#: ``valuation`` / ``risk`` / ``position`` blocks are gone (a stored
#: v8–v10 block projects onto the dim its codes named —
#: :func:`_legacy_continuous`). Every TRAINED kernel's payload lists
#: every dim its study probed, inert or live (:data:`PARAMS_VERSION`).
#: The NEUTRAL kernel (no gate map, no history, no dim — what an
#: untrained portfolio runs) serializes exactly as it did before, so its
#: fingerprint and version do not move (:data:`PARAMS_VERSION_NEUTRAL` —
#: the live runs of untrained codes stay "up to date"). v10 (2026-12-14)
#: = the DAY-POTENTIAL history (``history`` rows carry ``buy`` / ``sell``
#: day weights, no per-family ``weights``) AND an explicitly listed set
#: of three continuous-kernel blocks. v9 (2026-12-14) = the block may
#: carry the SIGNAL NORMALIZATION block (``normalize``). v8 (2026-12-13)
#: = the block may carry the three continuous-kernel blocks. v7
#: (2026-12-12) = the convolution-kernel comb replaces the weight-matrix
#: comb (v6 and older): a former ``comb`` block in a stale trained row is
#: IGNORED (the row resolves to the default kernel with a logged
#: warning — the matrix setup is removed).
#: The position dim's RULE changed on 2026-12-15 WITHOUT a version bump:
#: the payload carries a dim's NAME and WEIGHT, never its formula, and no
#: stored TRAINED row carried a live position weight at the switch (the
#: dim had never been committed) — so no fingerprint moves and no re-run
#: wave starts. A live ``position`` weight in a payload written before
#: that date (one INACTIVE 2026-12-13 run row on index 000001 names 0.5)
#: now applies the corrected rule.
PARAMS_VERSION: int = 12

#: The version a TRAINED kernel stamps whose history rows are all the
#: ``total`` descriptor — the v11 payload, unchanged (no ``desc`` key,
#: lags inside the former matrix's reach).
PARAMS_VERSION_TOTAL_ONLY: int = 11

#: The version the NEUTRAL kernel stamps with the normalization ON — the
#: unchanged v9 payload (an untrained portfolio's fingerprint does not
#: move with the v10 / v11 shapes).
PARAMS_VERSION_NEUTRAL: int = 9

#: The version the NEUTRAL kernel stamps with the normalization switched
#: OFF — the v7 shape, unchanged (no normalize block, no continuous dim).
PARAMS_VERSION_NO_TODAY: int = 7


def _check_weight_map(weights: Dict[str, float], what: str) -> None:
    for family, value in weights.items():
        if not math.isfinite(value) or value < 0.0:
            raise ValueError(
                f"kernel {what} weight '{family}' = {value!r} must be a "
                "finite non-negative number"
            )


class HistoryDayCfg(BaseModel):
    """One row of the history kernel's DESCRIPTOR TENSOR: a lag day
    t-``lag`` × one DESCRIPTOR and its two side weights.

    ``desc`` names what the day carries per side (the registry
    :data:`~strategy.factors_and_algos._kernel.data_definitions.HISTORY_DESCRIPTORS`:
    ``any`` / ``count`` / ``total`` / ``mean`` / ``max`` — the trainer
    sweeps ``count`` / ``total`` / ``max`` since 2026-12-15; a row naming
    ``any`` or ``mean`` was trained before and reads as recorded); a row
    that carries none is ``total`` — the former day potential, the accumulated
    families' gate-weighted side mass (0..100 — see
    :mod:`strategy.factors_and_algos._kernel.pipeline`). ``buy`` scales
    that day's BUY reading, ``sell`` its SELL reading. Both at 0 = the
    cell is out of the history. The cells cover every lag day ×
    descriptor × side, however many families ride the gate."""

    model_config = {"extra": "forbid"}

    lag: int = Field(ge=1, le=max(HISTORY_LAGS))
    buy: float = Field(default=0.0, ge=0.0, allow_inf_nan=False)
    sell: float = Field(default=0.0, ge=0.0, allow_inf_nan=False)
    desc: str = Field(default=DEFAULT_HISTORY_DESCRIPTOR)

    @field_validator("desc")
    @classmethod
    def _desc_known(cls, value: str) -> str:
        """A row may only name a registered descriptor — an unknown name
        fails the row's validation (the tolerant loader drops the row
        with a logged warning, never a crash)."""
        if value not in HISTORY_DESCRIPTOR_NAMES:
            raise ValueError(
                f"unknown history descriptor {value!r} — one of "
                f"{list(HISTORY_DESCRIPTOR_NAMES)}")
        return value

    def is_off(self) -> bool:
        """True when the cell carries no weight on either side."""
        return self.buy == 0.0 and self.sell == 0.0


class ContinuousDimCfg(BaseModel):
    """One CONTINUOUS DIM's weight — a dim is ONE rule over one
    continuous series (the registry:
    :mod:`strategy.factors_and_algos._kernel.sources`): ``valuation.pe``,
    ``valuation.pe_ratio``, ``risk.roof_floor_gap.slope_60d``,
    ``position`` … A dim at weight 0 is INERT; a trained payload lists
    every dim its study probed, inert or live."""

    model_config = {"extra": "forbid"}

    name: str
    weight: float = Field(default=0.0, ge=0.0, allow_inf_nan=False)

    @property
    def is_live(self) -> bool:
        """True when the dim carries weight (its rule scales decisions)."""
        return self.weight > 0.0


class NormalizeCfg(BaseModel):
    """The SIGNAL NORMALIZATION — the kernels' input stage.

    When enabled (the default) every picked-up event is sized by its
    recorded confidence's own-history percentile rank instead of the
    flat full-size replay: ``conf = 100 · (floor + (1 − floor) · rank)``
    with the rank taken within the event's own family, side and code
    (:mod:`strategy.factors_and_algos._kernel.normalize`). ``floor`` is
    the band's floor as a fraction of full size —
    :data:`~strategy.factors_and_algos._kernel.data_definitions.DEFAULT_NORMALIZE_FLOOR`
    keeps every event firing alone for up to 15 gate families (a lone
    event reads ``conf / N`` in the gate average against the dust
    threshold 5.0), so the stage scales a decision and never removes
    one. ``enabled = False`` restores the flat ±100 replay.
    """

    model_config = {"extra": "forbid"}

    enabled: bool = True
    floor: float = Field(
        default=DEFAULT_NORMALIZE_FLOOR, ge=0.0, le=1.0, allow_inf_nan=False)

    def rank_of(self, magnitude: float) -> Optional[float]:
        """The own-history rank a normalized magnitude encodes — the
        inverse of the band map
        (:meth:`strategy.factors_and_algos._kernel.normalize.SignalNormalizer.magnitude_of`);
        None when the stage is off or the band has no width (every event
        is full size)."""
        if not self.enabled or self.floor >= 1.0:
            return None
        return (float(magnitude) / 100.0 - self.floor) / (1.0 - self.floor)

    def describe(self) -> str:
        """The stage's one-line face for the run logs — ``on 75-100`` /
        ``off`` (the band the ranks are mapped onto)."""
        if not self.enabled:
            return "off"
        return f"on {100.0 * self.floor:g}-100"


class KernelParams(BaseModel):
    """The full kernel configuration payload — the gate kernel, the
    history kernel's descriptor tensor (lag day × descriptor × side),
    the amplification factor, the continuous dims and the signal
    normalization.

    An EMPTY ``gate`` map is the naive gate (every FAMILY dim 1.0 — the
    equal-weight blend over the selection's gate families; the custom
    family joins only through its individual rule dims, which a neutral
    map does not name). A NON-empty map defines every weight: a dim it
    does not name is out of the gate (weight 0). An EMPTY ``history``
    list is the default (history OFF). An EMPTY ``continuous`` list is
    the default (every dim inert); a dim at weight 0 is inert. The
    normalization is ON at its default floor (it is the kernels' input
    stage, never a trained param)."""

    model_config = {"extra": "forbid"}

    enabled: bool = True
    gate: Dict[str, float] = Field(default_factory=dict)
    history: List[HistoryDayCfg] = Field(default_factory=list)
    amplify: float = Field(default=1.0, ge=0.0)
    continuous: List[ContinuousDimCfg] = Field(default_factory=list)
    position_window: int = Field(default=DEFAULT_POSITION_WINDOW, ge=2)
    normalize: NormalizeCfg = Field(default_factory=NormalizeCfg)

    @model_validator(mode="after")
    def _check(self) -> "KernelParams":
        _check_weight_map(self.gate, "gate")
        cells = [(k.lag, k.desc) for k in self.history]
        if len(set(cells)) != len(cells):
            raise ValueError(
                f"kernel history cells (lag, descriptor) must be unique, "
                f"got {cells}")
        names = [dim.name for dim in self.continuous]
        if len(set(names)) != len(names):
            raise ValueError(
                f"kernel continuous dims must be unique, got {names}")
        return self

    # ------------------------------------------------------------------
    # Lookups
    # ------------------------------------------------------------------
    def gate_weights_of(self, families: List[str]) -> Dict[str, float]:
        """The per-FAMILY-dim gate weights a blend applies.

        An empty gate map is the naive gate over the selection (every
        family 1.0). Otherwise the map defines every weight — a family
        it does not name is out of the gate (weight 0), logged once per
        call, never a crash. A ``RULE_DIM_FAMILIES`` member (custom —
        "remove custom (netted)", 2026-12-15) carries no family dim: it
        is left out here and joins the gate only through its
        ``custom:<sub_type>`` dims (:meth:`gate_dim_weights_of`).
        """
        gate_families = [f for f in families if f not in RULE_DIM_FAMILIES]
        if not self.gate:
            return {f: 1.0 for f in gate_families}
        weights = {f: self.gate[f] for f in gate_families if f in self.gate}
        missing = [f for f in gate_families if f not in self.gate]
        if missing:
            logger.warning(
                "[kernel] gate names no weight for %s — weight 0",
                ", ".join(missing),
            )
            for f in missing:
                weights[f] = 0.0
        return weights

    def gate_dim_weights_of(
        self, families: List[str],
    ) -> Tuple[Dict[str, float], List[str]]:
        """The per-DIM gate weights a blend applies over the gate's
        DIMENSIONS (``_kernel.gate_dims``): the family dims — the
        ``gate_weights_of`` semantics, an empty map the naive gate —
        plus the dim keys the gate map names (``custom:<sub>:<side>`` /
        ``compounding:<family>``), each at its stored weight.

        Returns ``(weights, dim_keys)``: the weight per resolved dim key
        (the family dims always, the named dim keys beside them) and the
        dim keys the map names, in the map's own order — the blend
        resolves their columns and drops the ones the frame does not
        carry (logged once per call). A NEUTRAL map (empty) names no
        dim: the extras sit out of the gate entirely and the blend is
        bit-identical to the family-only gate. A map key naming a
        rules-only family, or a NETTED ``custom:<sub>`` rule key (the
        per-side dims replaced the netted rule dims 2026-12-17), is
        IGNORED — logged once per key per process, never a crash; the
        kernel's other weights apply as recorded."""
        weights = self.gate_weights_of(families)
        if not self.gate:
            return weights, []
        dim_keys = [key for key in self.gate if ":" in key]
        for key in dim_keys:
            if key in RULE_DIM_FAMILIES:
                kind = "family"
            elif (key.partition(DIM_SEP)[0] == "custom"
                  and key.partition(DIM_SEP)[2].isdigit()
                  and parse_gate_dim(key) is None):
                kind = "netted rule"
            else:
                weights[key] = float(self.gate[key])
                continue
            if key not in _WARNED_RULES_ONLY:
                _WARNED_RULES_ONLY.add(key)
                logger.warning(
                    "[kernel] gate map names the netted '%s' (%s dim) — "
                    "removed (2026-12-15 the family, 2026-12-17 the rules "
                    "split to per-side dims custom:<sub>:<side>); its "
                    "weight %g is IGNORED — retrain to weight the "
                    "per-side dims",
                    key, kind, self.gate[key])
        return weights, dim_keys

    def history_cells(self) -> List[Tuple[int, str, float, float]]:
        """The tensor's LIVE cells — ``(lag, descriptor, buy weight,
        sell weight)`` over the rows that carry at least one non-zero
        weight, sorted by lag then the descriptor's registry order: the
        order the blend accumulates them in (an off cell is dropped —
        the blend never shifts for it)."""
        order = {spec.name: spec.index for spec in HISTORY_DESCRIPTORS}
        return [
            (day.lag, day.desc, day.buy, day.sell)
            for day in sorted(self.history,
                              key=lambda d: (d.lag, order[d.desc]))
            if not day.is_off()
        ]

    def has_descriptor_axis(self) -> bool:
        """True when a history row names a descriptor other than
        ``total`` — a shape the v11 payload cannot carry."""
        return any(day.desc != DEFAULT_HISTORY_DESCRIPTOR
                   for day in self.history)

    def dim_weight(self, name: str) -> float:
        """One continuous dim's weight — 0 when the dim is not listed."""
        for dim in self.continuous:
            if dim.name == name:
                return dim.weight
        return 0.0

    def live_dims(self) -> List[ContinuousDimCfg]:
        """The continuous dims that carry weight, in the listed order."""
        return [dim for dim in self.continuous if dim.is_live]

    def live_dim_weights(self) -> Dict[str, float]:
        """``{dim name: weight}`` over the live continuous dims, in the
        listed order."""
        return {dim.name: dim.weight for dim in self.continuous
                if dim.is_live}

    def has_continuous(self) -> bool:
        """True when at least one continuous dim carries weight (the
        blend takes its scaling path); False = the blend without the
        continuous-kernel stage, bit-identical."""
        return any(dim.is_live for dim in self.continuous)

    def is_trained(self) -> bool:
        """True when the kernel departs from the neutral one in a
        TRAINED dimension — a gate map, a day row, or a live continuous
        dim (the amplification alone shapes nothing without a history,
        so it does not count). Such a kernel's payload lists the dim set
        explicitly."""
        return bool(self.gate) or bool(self.history) or self.has_continuous()

    @classmethod
    def sources_probe(cls, sec_type: str) -> "KernelParams":
        """A kernel with EVERY curve dim of ``sec_type`` switched on —
        what the trainer hands the collector so ONE fetch carries every
        curve its candidates may read (the collector fetches the curves
        only for a kernel whose dims read them). Its weights are never
        blended. The normalization rides at its default (on): the
        trainer's fetch normalizes the families' events once, before the
        search starts."""
        return cls(continuous=[
            ContinuousDimCfg(name=spec.name, weight=1.0)
            for spec in dims_for(sec_type) if spec.rank_col is not None])

    # ------------------------------------------------------------------
    # The persisted shape
    # ------------------------------------------------------------------
    def params_dump(self) -> Dict[str, Any]:
        """The kernel as a run's params carry it (``params["kernel"]`` and
        a trained ``algo_configs`` row).

        A TRAINED kernel (:meth:`is_trained`) lists the continuous dims
        explicitly — ``continuous`` (every dim the study probed, inert
        or live, possibly empty) and ``position_window``. The NEUTRAL
        kernel leaves both OUT, so its payload is exactly what it was
        before the v10 / v11 shapes (same keys, same values — the
        fingerprint of an untrained portfolio does not move). The
        NORMALIZATION block is carried whenever the stage is on (the
        default) and left out when it is off. An off cell (both weights
        0) is never carried, and a ``total`` row carries no ``desc`` key
        (the v11 shape — a kernel of ``total`` rows only dumps as it
        always did, so its run's fingerprint does not move either)."""
        out: Dict[str, Any] = self.model_dump()
        if not self.is_trained():
            out.pop("continuous")
            out.pop("position_window")
        if not self.normalize.enabled:
            out.pop("normalize")
        out["history"] = [
            {key: value for key, value in day.items()
             if key != "desc" or value != DEFAULT_HISTORY_DESCRIPTOR}
            for day in out["history"]
            if day["buy"] != 0.0 or day["sell"] != 0.0
        ]
        return out

    @property
    def params_version(self) -> int:
        """The ``params_version`` a payload built by :meth:`params_dump`
        stamps: :data:`PARAMS_VERSION` (12) for a trained kernel that
        names a history descriptor, :data:`PARAMS_VERSION_TOTAL_ONLY`
        (the unchanged v11 shape) for one whose rows are all ``total``,
        :data:`PARAMS_VERSION_NEUTRAL` (9) for the neutral kernel with
        the normalization on, :data:`PARAMS_VERSION_NO_TODAY` (the
        unchanged v7 shape) for the neutral kernel with it off."""
        if self.is_trained():
            return (PARAMS_VERSION if self.has_descriptor_axis()
                    else PARAMS_VERSION_TOTAL_ONLY)
        if self.normalize.enabled:
            return PARAMS_VERSION_NEUTRAL
        return PARAMS_VERSION_NO_TODAY


#: The standing default: the neutral kernel — the naive gate (the
#: equal-weight blend), history OFF, amplification inert, no continuous
#: dim, the signal normalization ON at its default floor. What an
#: untrained portfolio runs. Named for the readers that mean "the
#: default" rather than "a config".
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


def legacy_day_mean(weights: Any) -> float:
    """The mean finite family weight of a pre-2026-12-14 history row —
    the weight its projection onto the day matrix carries on both sides
    (the logged projection is :func:`_legacy_day`; this is its silent
    read for a caller that only displays the weights the blend applied)."""
    if not isinstance(weights, dict):
        return 0.0
    values = [float(w) for w in weights.values()
              if isinstance(w, (int, float)) and math.isfinite(w)]
    return (sum(values) / len(values)) if values else 0.0


def _legacy_day(raw: Dict[str, Any]) -> Optional["HistoryDayCfg"]:
    """A pre-2026-12-14 history row — ``{lag, weights: {family: w}}`,
    a weight per (lag, family) — PROJECTED onto the history's ``total``
    descriptor: the day's buy and sell weight are both the row's mean
    family weight (it keeps the lag structure of an already-shipped
    kernel until it is retrained; logged once per row). None when the
    row does not carry a usable lag."""
    weights = raw.get("weights")
    lag = raw.get("lag")
    if not isinstance(weights, dict) or not isinstance(lag, int):
        return None
    mean = legacy_day_mean(weights)
    logger.warning(
        "[kernel] legacy per-family history row (lag %s) projected onto "
        "the history's total descriptor — buy = sell = mean family "
        "weight %.4g; retrain to store the descriptor tensor", lag, mean)
    try:
        return HistoryDayCfg(lag=lag, buy=mean, sell=mean)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[kernel] ignoring invalid legacy history row (%s)",
                       exc)
        return None


def _lenient_kernel_day(raw: Any) -> Optional[HistoryDayCfg]:
    if not isinstance(raw, dict):
        return None
    if "weights" in raw and "buy" not in raw:
        return _legacy_day(raw)
    try:
        return HistoryDayCfg.model_validate(raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[kernel] ignoring invalid history day row (%s)", exc)
        return None


def _lenient_kernel_part(raw: Any, model: type, what: str) -> BaseModel:
    """Validate one kernel sub-block (the normalization); anything
    invalid resolves to the default block — never the whole kernel,
    never a crash."""
    if not isinstance(raw, dict):
        return model()
    try:
        return model.model_validate(raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[kernel] ignoring invalid %s block (%s) — default",
                       what, exc)
        return model()


def _stored_weight(raw: Any, what: str) -> float:
    """A stored weight — a finite non-negative number; anything else
    reads 0 (inert), with a warning when a value was there at all."""
    if raw is None:
        return 0.0
    if isinstance(raw, (int, float)) and not isinstance(raw, bool) \
            and math.isfinite(raw) and raw >= 0.0:
        return float(raw)
    logger.warning("[kernel] ignoring invalid %s weight %r — 0", what, raw)
    return 0.0


def _lenient_dims(raw: Any) -> List[ContinuousDimCfg]:
    """The ``continuous`` list of a v11 block — one ``{name, weight}``
    row per dim. A malformed row is dropped and an invalid weight reads
    0 (inert) — never the whole kernel, never a crash. A dim name is
    kept as written: a name the registry does not know is the blend's to
    ignore (logged there, once per blend). A repeated name keeps its
    first row."""
    if not isinstance(raw, list):
        return []
    dims: List[ContinuousDimCfg] = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) \
                or not item["name"]:
            logger.warning("[kernel] ignoring malformed continuous dim row %r",
                           item)
            continue
        name = item["name"]
        if name in seen:
            continue
        seen.add(name)
        dims.append(ContinuousDimCfg(
            name=name, weight=_stored_weight(item.get("weight"),
                                             f"continuous dim '{name}'")))
    return dims


def _legacy_code(block: Dict[str, Any], key: str) -> Optional[int]:
    """A v8–v10 block's curve code — an int when it names one."""
    value = block.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) \
        and value >= 0 else None


def _legacy_continuous(
    raw: Dict[str, Any], blocks: List[str], sec_type: Optional[str],
) -> Tuple[List[ContinuousDimCfg], int]:
    """A pre-v11 kernel's ``valuation`` / ``risk`` / ``position`` blocks
    — one curve per family — PROJECTED onto the dims their codes named
    (an unset code takes the scope's default, so ``sec_type`` matters
    for the debt valuation default). The three dims are listed, inert or
    live, in the place of the blocks; the position block's ``window``
    becomes ``position_window``. Logged once per kernel: retrain to store
    the dim list."""
    dims: List[ContinuousDimCfg] = []
    window = DEFAULT_POSITION_WINDOW
    if "valuation" in blocks:
        block = raw["valuation"]
        dims.append(ContinuousDimCfg(
            name=legacy_valuation_dim(
                _legacy_code(block, "valuation_type"), sec_type),
            weight=_stored_weight(block.get("weight"), "valuation")))
    if "risk" in blocks:
        block = raw["risk"]
        dims.append(ContinuousDimCfg(
            name=legacy_risk_dim(_legacy_code(block, "risk_type"),
                                 _legacy_code(block, "risk_sub_type")),
            weight=_stored_weight(block.get("weight"), "risk")))
    if "position" in blocks:
        block = raw["position"]
        dims.append(ContinuousDimCfg(
            name=POSITION_DIM,
            weight=_stored_weight(block.get("weight"), "position")))
        value = block.get("window")
        if isinstance(value, int) and not isinstance(value, bool) and value >= 2:
            window = value
    logger.warning(
        "[kernel] legacy continuous-kernel block(s) %s projected onto the "
        "dims %s (v11 shape); retrain to store the dim list", blocks,
        ", ".join(f"{dim.name}:{dim.weight:g}" for dim in dims))
    return dims, window


def coerce_kernel(raw: Any, sec_type: Optional[str] = None) -> KernelParams:
    """Tolerantly build :class:`KernelParams` from a params-dict value.

    Accepts None / missing (→ the default config), a JSON string, or a
    dict. Unknown keys are dropped, an invalid block falls back to the
    default — never raises on a stale row. A pre-2026-12-14 history row
    (per-family ``weights``) projects onto the day matrix
    (:func:`_legacy_day`); a v8–v10 kernel's ``valuation`` / ``risk`` /
    ``position`` blocks project onto the dims their codes named
    (:func:`_legacy_continuous` — ``sec_type`` picks the scope's default
    curve where a block names none).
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
            k for k in (_lenient_kernel_day(item) for item in history)
            if k is not None
        ]
    amplify = raw.get("amplify")
    if isinstance(amplify, (int, float)) and math.isfinite(amplify) \
            and amplify >= 0.0:
        fields["amplify"] = float(amplify)
    # The continuous dims: the v11 dim list, else the v8–v10 blocks
    # projected onto the dims their codes named.
    legacy = [key for key in ("valuation", "risk", "position")
              if isinstance(raw.get(key), dict)]
    if isinstance(raw.get("continuous"), list):
        fields["continuous"] = _lenient_dims(raw["continuous"])
    elif legacy:
        fields["continuous"], fields["position_window"] = _legacy_continuous(
            raw, legacy, sec_type)
    window = raw.get("position_window")
    if isinstance(window, int) and not isinstance(window, bool) and window >= 2:
        fields["position_window"] = window
    # The normalization is the kernels' INPUT stage and on by default: a
    # row that predates it (no block) or carries an invalid one resolves
    # to the default stage — never to "off" (the flat replay is an
    # explicit ``{"enabled": false}``).
    fields["normalize"] = _lenient_kernel_part(
        raw.get("normalize"), NormalizeCfg, "normalize").model_dump()
    try:
        return KernelParams.model_validate(fields)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[kernel] ignoring invalid kernel block (%s)", exc)
        return KernelParams()


def resolve_kernel(
    db_params: Optional[dict], cli_overrides: Optional[dict],
    sec_type: Optional[str] = None,
) -> KernelParams:
    """The ONE place the kernel sourcing precedence lives:

    default config (code) < DB row ``params["kernel"]`` < CLI overrides.

    ``db_params`` is the algo_configs row for the portfolio strategy_name
    (may be None / lack ``kernel`` — default rows, stale matrix rows).
    Overrides replace the config WHOLESALE (the ``kernel`` key is always
    written whole — the loader's merge is shallow by design).
    ``sec_type`` is the scope's: a stored v8–v10 block that names no
    curve code projects onto that scope's default dim.

    The DB layer is coerced tolerantly (a stored row is data, never an
    operator: a stale block — e.g. a former weight-matrix ``comb`` row —
    resolves to the default kernel with a logged warning instead of
    failing the run); CLI overrides stay strict — they were validated at
    startup.
    """
    merged = DEFAULT_KERNEL.model_dump()
    if isinstance(db_params, dict):
        stored = coerce_kernel(db_params.get("kernel"), sec_type=sec_type)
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
    "DEFAULT_KERNEL",
    "ContinuousDimCfg",
    "HistoryDayCfg",
    "KernelParams",
    "NormalizeCfg",
    "PARAMS_VERSION",
    "PARAMS_VERSION_NEUTRAL",
    "PARAMS_VERSION_NO_TODAY",
    "PARAMS_VERSION_TOTAL_ONLY",
    "coerce_kernel",
    "legacy_day_mean",
    "resolve_kernel",
]
