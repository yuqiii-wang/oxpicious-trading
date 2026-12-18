"""The GATE KERNEL's dimensions — the vocabulary + the shared derivation
(strategy.factors_and_algos._kernel.gate_dims).

The gate kernel's constituents are DIMS (2026-12-15, user-directed
"refactor gate and history to reference 3 · CONTINUOUS KERNELS to by
kernel and dimension; for gate, should add custom (add individual
custom rules signals) and amplification, and short term movs; also
there are newly set up short term move compounding signals, add them
as well") — the same per-dim shape the continuous kernels' registry
uses. One dim = one signal series the gate averages at t:

  - a FAMILY dim — a Short-Term Movs family (the key is the bare family
    name, ``mov_rsi``; the frame column ``sig_<family>``). What the gate
    always carried.
  - an INDIVIDUAL CUSTOM RULE dim — the Analysis Signals Custom page's
    positive rules, ONE DIM PER RULE SIDE since 2026-12-17 (user-directed
    "bring all custom signals to strategy singleton to get optimized" —
    the netted per-rule dim ``custom:<sub_type>`` it replaced let one
    weight cover both sides; the per-side dims let training zero a rule's
    losing side on its own). The key ``custom:<sub>:buy`` /
    ``custom:<sub>:sell``; the columns ``sig_custom_<sub>_<side>`` (+ the
    rule's sized confidence on that side's fire days, negative-signed on
    the sell side; a day the rule fired BOTH sides — the tier's tie —
    reads 0 on both dims). The custom family joins the gate ONLY through
    these (:data:`RULE_DIM_FAMILIES`; the netted dim is retired — a
    stored gate map keyed ``custom`` or ``custom:<sub>`` is read with
    that key ignored, the one-time legacy warning in
    :mod:`..._kernel.config`); the rules are TODAY-ONLY like the family —
    a rule fire is a day-0 trigger. The rule vocabulary is DATA-DRIVEN:
    imported from the custom tier's own config
    (``analysis.analysis_signals.custom.config.POSITIVE_RULE_SUB_TYPES``)
    so a new custom rule joins the gate without touching this module.
  - a COMPOUNDING dim — the family's CO-FIRE signal (the key
    ``compounding:<family>``; the column ``sig_compounding_<family>``):
    the family's own signal on the (code, date) day-sides where at
    least ``MIN_FAMILIES`` detection families fire the SAME side (the
    co-fire twin's population, ``analysis/analysis_signals/compounding``
    — the same-side co-occurrence that COMPOUNDS). Also TODAY-ONLY: the
    confirmation is a day-0 fact, and the history's ``count`` descriptor
    already carries the co-fire structure over the accumulated families.

Beside the gate dims, the custom tier's ADMITTED no-action marks carry
their own trainable vocabulary: the ``no_action`` params block's
per-rule admission flags (``rules``: one on/off per admitted rule —
:data:`ADMITTED_RULE_SUB_TYPES`, also imported from the custom tier's
config; 6604 no_jump is structurally outside the marks view). The
trainer's Stage A sweeps them as binary coordinates beside the gate
dims.

A dim is accumulated into a day's potentials ONLY when it is a bare
family the ``TODAY_ONLY_FAMILIES`` vocabulary does not name — the
history kernel's accumulated set is exactly the Short-Term Movs
families, whatever the gate's dim set is. The gate's FAMILY dims are
the selection's families less the ``RULE_DIM_FAMILIES`` (custom joins
through its rule dims alone — an untrained portfolio carries the rules
at weight 0, like every dim key a neutral map does not name).

The derivation helpers serve the three callers that must agree on the
arithmetic — the collector's mixed blend, the trainer's pre-aligned
packer (:mod:`..._kernel.train.evaluate`) and the forecast's synthetic
bar (:mod:`strategy.forecast_next_day.decision`):
  - :func:`cofire_counts` — per row, how many partner families fire
    each side (host numpy over a ``(F, N)`` signal matrix);
  - :func:`cofire_values` — one row's per-family co-fire values (the
    synthetic bar's scalars).
"""
from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Sequence

import numpy as np

from _common.labels import SIGNAL_SUB_TYPE_LABEL, SIGNAL_TYPE_CODE

from analysis.analysis_signals.custom.config import (
    ADMITTED_RULE_SUB_TYPES,
    POSITIVE_RULE_SUB_TYPES,
)

from strategy.factors_and_algos._kernel.data_definitions import (
    RULE_DIM_FAMILIES,
    TODAY_ONLY_FAMILIES,
)

#: The gate map's key prefix of an INDIVIDUAL CUSTOM RULE dim —
#: ``custom:<sub>:<side>`` (the rule's ``signal_sub_type`` code + the
#: side word).
CUSTOM_DIM_PREFIX: str = "custom:"

#: The gate map's key prefix of a COMPOUNDING dim —
#: ``compounding:<family>`` (the family's co-fire signal).
COMPOUNDING_DIM_PREFIX: str = "compounding:"

#: The separator that marks a DIM key in the gate map (a bare key is a
#: family).
DIM_SEP: str = ":"

#: The two SIDE words of a per-side custom rule dim's key — the
#: 'action' domain's words in code order (0 buy / 1 sell).
DIM_SIDES: tuple = ("buy", "sell")

#: The POSITIVE custom rules — the individual custom rules signals the
#: gate's ``custom`` kernel carries, one PER-SIDE dim per rule since
#: 2026-12-17. Imported from the custom tier's config (the SINGLE
#: SOURCE — the gate hardcoded its own copy of the tuple before, and a
#: new custom rule had to be added in two places). The tier's NO-ACTION
#: rules are advice against an action and never replayable — they ride
#: :data:`ADMITTED_RULE_SUB_TYPES`' admission flags, not the gate.
CUSTOM_RULE_SUB_TYPES: tuple = POSITIVE_RULE_SUB_TYPES

#: The column prefix of a custom rule dim's signal column —
#: ``sig_custom_<sub>[_<side>]``.
_CUSTOM_COL_PREFIX: str = "sig_custom_"

#: The dims' kinds (a dim's ``kind`` — the gate table's kernel groups in
#: the UI: the bare families under "short term movs", the rules under
#: "custom", the co-fire signals under "compounding").
KIND_FAMILY: str = "family"
KIND_CUSTOM_RULE: str = "custom_rule"
KIND_COMPOUNDING: str = "compounding"


class GateDim(NamedTuple):
    """One gate dimension — the gate map's key, its kind, the family that
    bears it, (a custom rule dim) the rule's sub type and (a per-side
    rule dim) the side word."""

    key: str
    kind: str
    family: str
    sub_type: Optional[int] = None
    side: Optional[str] = None

    @property
    def label(self) -> str:
        """The dim's display label — the family itself; the rule's
        ``static.label_dim`` name + the side word on a per-side dim
        (the ``(<sub_type>)`` number suffix is GONE — user-directed
        2026-12-17); the bearer family's co-fire."""
        if self.kind == KIND_CUSTOM_RULE:
            name = SIGNAL_SUB_TYPE_LABEL.get(self.sub_type) or "?"
            if self.side:
                return f"{name} {self.side}"
            return name
        if self.kind == KIND_COMPOUNDING:
            return f"{self.family} co-fire"
        return self.family


def parse_gate_dim(key: str) -> Optional[GateDim]:
    """Parse one gate map key into its dim — ``None`` for a bare key that
    is not a family-shaped dim (never expected: a bare key IS a family),
    a ``custom:`` key that does not name a positive rule's side (a stale
    / foreign key the blend must not resolve — a NETTED ``custom:<sub>``
    key is retired since 2026-12-17 and resolves to nothing; the
    one-time warning lives in ``_kernel.config.gate_dim_weights_of``) or
    an unknown side word."""
    if DIM_SEP not in key:
        return GateDim(key, KIND_FAMILY, key)
    prefix, _, rest = key.partition(DIM_SEP)
    if prefix == "custom":
        sub_part, _, side = rest.partition(DIM_SEP)
        try:
            sub = int(sub_part)
        except ValueError:
            return None
        if sub not in CUSTOM_RULE_SUB_TYPES:
            return None
        if side in DIM_SIDES:
            return GateDim(key, KIND_CUSTOM_RULE, "custom", sub, side)
        # the netted ``custom:<sub>`` key — retired with the per-side
        # dims; nothing resolves.
        return None
    if prefix == "compounding" and rest:
        return GateDim(key, KIND_COMPOUNDING, rest)
    return None


def custom_rule_dim(sub: int, side: str) -> GateDim:
    """The per-side custom rule dim for a (rule, side) pair — the one
    constructor ``available_gate_dims`` and the column helper agree on."""
    return GateDim(
        f"{CUSTOM_DIM_PREFIX}{sub}{DIM_SEP}{side}",
        KIND_CUSTOM_RULE, "custom", sub, side)


def rule_dim_of_column(col: str) -> Optional[GateDim]:
    """The custom rule dim a ``sig_custom_*`` frame column carries — the
    SHARED grammar the pack (:mod:`..._kernel.train.evaluate`), the
    forecast's synthetic bar (:mod:`strategy.forecast_next_day.decision`)
    and the algo's own ``SIGNAL_DIM_OUTPUTS`` read, so the packed dim-key
    order and ``available_gate_dims`` cannot drift:
    ``sig_custom_<sub>_<side>`` → the per-side dim; a bare
    ``sig_custom_<sub>`` (a retired netted column) → ``None``."""
    if not col.startswith(_CUSTOM_COL_PREFIX):
        return None
    rest = col[len(_CUSTOM_COL_PREFIX):]
    head, _, tail = rest.rpartition("_")
    if head and head.isdigit() and tail in DIM_SIDES:
        sub = int(head)
        if sub not in CUSTOM_RULE_SUB_TYPES:
            return None
        return custom_rule_dim(sub, tail)
    return None


def dim_signal_col(dim: GateDim) -> str:
    """The frame column the dim's signal rides — ``sig_<family>`` for a
    family dim, ``sig_custom_<sub>_<side>`` for a per-side rule dim,
    ``sig_compounding_<family>`` for a co-fire dim."""
    if dim.kind == KIND_CUSTOM_RULE:
        if dim.side:
            return f"{_CUSTOM_COL_PREFIX}{dim.sub_type}_{dim.side}"
        return f"{_CUSTOM_COL_PREFIX}{dim.sub_type}"
    if dim.kind == KIND_COMPOUNDING:
        return f"sig_compounding_{dim.family}"
    return f"sig_{dim.family}"


def dim_share_col(dim: GateDim) -> str:
    """The gate-share evidence column the blend writes for the dim — the
    ``algo_w_`` prefix over the column-safe key (a dim key's separator
    becomes an underscore)."""
    return f"algo_w_{dim.key.replace(DIM_SEP, '_')}"


def is_accumulated(dim: GateDim) -> bool:
    """True when the dim enters a day's potentials — a bare family the
    today-only vocabulary does not name. The custom rules (the family
    and the individual rules alike) and the co-fire dims are day-0
    triggers: never accumulated."""
    return dim.kind == KIND_FAMILY and dim.family not in TODAY_ONLY_FAMILIES


def is_gate_family(name: str) -> bool:
    """True when a selection family carries its own FAMILY dim in the
    gate — false for a ``RULE_DIM_FAMILIES`` member (custom joins only
    through its individual rule dims; its netted signal is no gate
    input, 2026-12-15)."""
    return name not in RULE_DIM_FAMILIES


def parse_no_action_rules(rules: object) -> Dict[str, float]:
    """The ``no_action`` block's per-rule ADMISSION WEIGHTS —
    ``str(sub) -> float`` over :data:`ADMITTED_RULE_SUB_TYPES` (2026-12-17,
    user-directed "the no action also has weight": the boolean flags
    became weights in the signal-weight vocabulary; weight 0 = the
    rule's marks out of the pooled admission, >= 1 = the full drop of
    the marked side's own fires, in between the fires scale by
    ``1 - min(weight, 1)`` — the strongest enabled marking rule's
    weight wins the day-side). A stored BOOLEAN maps True -> 1.0 /
    False -> 0.0; an ABSENT rule -> 1.0 (the shipped default — the
    full suppression the block shipped with since 2026-12-16); a
    non-numeric value -> 1.0."""
    if not isinstance(rules, dict):
        rules = {}
    out: Dict[str, float] = {}
    for sub in ADMITTED_RULE_SUB_TYPES:
        key = str(sub)
        value = rules.get(key, rules.get(sub, True))
        if isinstance(value, bool):
            out[key] = 1.0 if value else 0.0
            continue
        try:
            weight = float(value)
        except (TypeError, ValueError):
            weight = 1.0
        out[key] = weight
    return out


def gate_family_names(families: Sequence[str]) -> List[str]:
    """The selection's families that carry a gate FAMILY dim, in the
    selection's order (the rules-only families left out)."""
    return [f for f in families if is_gate_family(f)]


def available_gate_dims(families: Sequence[str]) -> List[GateDim]:
    """The gate dims a selection carries, in the CANONICAL order the
    blend and the packer accumulate the gate in — the FAMILY dims first
    (the selection's families less the rules-only ones), then the dim
    keys the selection can carry SORTED BY KEY (the co-fire dims
    ``compounding:<family>``, then the individual custom rules
    ``custom:<sub>:<side>`` — the same order a gate map's sorted dim keys
    resolve in, which is what the compiled twin's packed rows mirror).

    The co-fire dims exist for every accumulated family whatever the
    kernel names — the collector derives their columns whenever the
    frame carries the families' signals, so the trainer's space (and
    Stage A's coordinate list) can list them unconditionally."""
    dims: List[GateDim] = [
        GateDim(f, KIND_FAMILY, f) for f in gate_family_names(families)]
    extras: List[GateDim] = []
    if "custom" in families:
        extras += [
            custom_rule_dim(sub, side)
            for sub in CUSTOM_RULE_SUB_TYPES
            for side in DIM_SIDES
        ]
    extras += [
        GateDim(f"{COMPOUNDING_DIM_PREFIX}{f}", KIND_COMPOUNDING, f)
        for f in families
        if f not in TODAY_ONLY_FAMILIES
    ]
    return dims + sorted(extras, key=lambda d: d.key)


def kernel_gate_dims(
    families: Sequence[str], gate_map: Dict[str, float],
) -> List[GateDim]:
    """The gate dims a BLEND resolves — the selection's FAMILY dims plus
    the dim keys the kernel's gate map names, SORTED BY KEY (the order
    the compiled twin's packed rows mirror; a key that does not parse is
    skipped, the blend's to warn about). A map key naming a rules-only
    family, or a NETTED ``custom:<sub>`` rule key (retired with the
    per-side dims, 2026-12-17), resolves to nothing: that weight is
    ignored."""
    dims: List[GateDim] = [
        GateDim(f, KIND_FAMILY, f) for f in gate_family_names(families)]
    for key in sorted(gate_map):
        if DIM_SEP not in key:
            continue
        dim = parse_gate_dim(key)
        if dim is not None and dim.key not in {d.key for d in dims}:
            dims.append(dim)
    return dims


def family_columns(families: Sequence[str]) -> List[str]:
    """The partner families' signal columns the co-fire derivation counts
    — every selected detection family plus the custom family's netted
    signal (the co-fire twin's partners: the families' positive
    ``history_signals`` rows ∪ the custom tier's positive fires)."""
    return [f"sig_{f}" for f in families]


def cofire_counts(partner_sigs: np.ndarray) -> tuple:
    """Per row, how many partner families fire each side — host numpy
    over a ``(F, N)`` matrix of the partners' signed signals (NaN → 0).
    Returns ``(cnt_buy, cnt_sell)``, each ``(N,)`` float64 (a family
    counts once per row; its own firing is counted)."""
    positive = np.nan_to_num(partner_sigs, nan=0.0) > 0.0
    negative = np.nan_to_num(partner_sigs, nan=0.0) < 0.0
    return (positive.sum(axis=0).astype(np.float64),
            negative.sum(axis=0).astype(np.float64))


def cofire_values(
    bearer_signals: Dict[str, float],
    partner_signals: Dict[str, float],
    min_families: int,
) -> Dict[str, float]:
    """One row's co-fire dim values — the scalars the synthetic bar's
    frame needs (the forecast's Blender). ``bearer_signals`` maps an
    accumulated family to its signed signal at the bar;
    ``partner_signals`` maps EVERY partner family (the detection
    families + custom) to theirs. A family's co-fire value is its own
    signal when the same-side partner count (itself included) reaches
    ``min_families``, else 0 — the same rule the frame derivation
    applies."""
    cnt_buy = sum(1 for v in partner_signals.values() if v > 0.0)
    cnt_sell = sum(1 for v in partner_signals.values() if v < 0.0)
    out: Dict[str, float] = {}
    for family, sig in bearer_signals.items():
        if sig > 0.0 and cnt_buy >= min_families:
            out[family] = sig
        elif sig < 0.0 and cnt_sell >= min_families:
            out[family] = sig
        else:
            out[family] = 0.0
    return out


def cofire_dim_values(
    partner_sigs: np.ndarray,
    bearer_sigs: np.ndarray,
    min_families: int,
) -> np.ndarray:
    """The co-fire dims' signal matrix — host numpy over pre-aligned
    arrays (the trainer's packer, the forecast's synthetic frame):
    ``partner_sigs`` ``(F, N)`` the partners' signed signals (NaN → 0),
    ``bearer_sigs`` ``(B, N)`` the accumulated families'. A bearer's
    co-fire value is its own signal where the same-side partner count
    (itself included) reaches ``min_families``, else 0 — the same rule
    :func:`cofire_values` applies to one row."""
    cnt_buy, cnt_sell = cofire_counts(partner_sigs)
    fires = (
        ((bearer_sigs > 0.0) & (cnt_buy >= min_families))
        | ((bearer_sigs < 0.0) & (cnt_sell >= min_families))
    )
    return np.where(fires, np.nan_to_num(bearer_sigs, nan=0.0), 0.0)


def is_detection_family(name: str) -> bool:
    """True when the algo name is a standalone detection family (the
    ``static.label_dim`` 'signal_type' vocabulary) — the co-fire
    twin's bearer AND partner set (the debt Roof/Floor algos and the
    oracle are not)."""
    return name in SIGNAL_TYPE_CODE


__all__ = [
    "ADMITTED_RULE_SUB_TYPES",
    "COMPOUNDING_DIM_PREFIX",
    "CUSTOM_DIM_PREFIX",
    "CUSTOM_RULE_SUB_TYPES",
    "DIM_SEP",
    "DIM_SIDES",
    "GateDim",
    "KIND_COMPOUNDING",
    "KIND_CUSTOM_RULE",
    "KIND_FAMILY",
    "available_gate_dims",
    "cofire_counts",
    "cofire_dim_values",
    "cofire_values",
    "custom_rule_dim",
    "dim_share_col",
    "dim_signal_col",
    "family_columns",
    "gate_family_names",
    "is_accumulated",
    "is_detection_family",
    "is_gate_family",
    "kernel_gate_dims",
    "parse_gate_dim",
    "parse_no_action_rules",
    "rule_dim_of_column",
]
