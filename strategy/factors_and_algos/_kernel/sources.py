"""The CONTINUOUS kernels' DIMENSIONS — every dim is a rule.

Registry + resolution only — no pandas, no DB (the fetch is
:mod:`strategy.factors_and_algos._kernel.fetch`, the rules that score the
series are :mod:`strategy.factors_and_algos._kernel.continuous`, the
blend :mod:`strategy.factors_and_algos._kernel.pipeline`).

EVERY DIM IS A RULE (2026-12-14, user-directed "refactor CONTINUOUS
KERNELS to that every dim is mapped to a rule, e.g., pe as a dim, pe
ratio another dim"). The continuous kernels are three FAMILIES over one
registry of DIMENSIONS; a dim is ONE continuous daily series and the ONE
rule that turns it into a signed TILT, with its own weight:

  VALUATION family — a dim per ``valuation_type`` curve of
  ``analysis_signals.valuation``, scored by its OWN-HISTORY TRAILING
  PERCENTILE RANK (``pct_rank``, the Signals Valuation page's default
  read) mapped to CHEAPNESS [-1, 1] (+1 = cheapest in its own trailing
  history — cheap tilts towards holding): a PE / PE ratio reads HIGH =
  dear, a yield spread or a premium reads HIGH = cheap
  (:data:`HIGH_IS_CHEAP`).

  RISK family — a dim per ``(risk_type, risk_sub_type)`` curve of
  ``analysis_signals.risk``, its rank mapped to RISK [-1, 1] (+1 = the
  curve's risk end — high risk tilts away from holding). The side is
  only named high / low: each curve's own rule says what its high end
  means (a range position at the roof, a margin balance at its
  leveraged peak, a since-extreme slope climbing fast).

  POSITION family — the strategy's own held position against its
  rolling reference (ENDOGENOUS: the level comes out of the book walk
  that also scales the decisions; it has no source curve). ITS RULE IS
  THE LIGHT SIDE ONLY (2026-12-15, user-directed "Correct position
  kernel" on the singleton-strategy-tuning skill's Part 35 record): a
  book BELOW the middle of its rolling range tilts away from holding (a
  smaller BUY, a bigger SELL), a heavy book adds nothing —
  ``tilt = weight × min(level, 0)`` (:func:`...continuous.dim_tilt`),
  the level read off the UN-SCALED walk. It was ``-weight × level`` on
  both sides (2026-12-13, a light book amplified the BUY), measured the
  wrong way round on 493 indices in both eras.

It was ONE curve per family (2026-12-13: "one valuation kernel ..., one
risk kernel ..., one position kernel"), each naming its curve by label
codes — of the curves a scope publishes, one per family was ever read.
A stored v8–v10 kernel block (``valuation`` / ``risk`` / ``position``)
projects onto the dim its codes named
(:mod:`strategy.factors_and_algos._kernel.config`).

A dim belongs to the sec_types its pipeline publishes it for
(:data:`ContinuousDimSpec.sec_types` — the margin balance left the
equity scopes on 2026-12-12 and rides industry + exchange; debt
publishes no risk curve); whether it has DATA on a study's frames is
probed, never assumed — a dim with no reading scores 0.
"""
from __future__ import annotations

from typing import Dict, NamedTuple, Optional, Tuple

from _common.labels import (
    RISK_SUB_TYPE_CODE,
    RISK_TYPE_CODE,
    VALUATION_TYPE_CODE,
)
from strategy.factors_and_algos._kernel.data_definitions import RANK_COL_PREFIX

#: The three continuous kernel families — the RULE KINDS a dim rides under.
VALUATION_FAMILY: str = "valuation"
RISK_FAMILY: str = "risk"
POSITION_FAMILY: str = "position"

#: The sec_types each curve family publishes for (the owning pipelines'
#: run scopes: analysis.analysis_signals.valuation / .risks config).
EQUITY_SEC_TYPES: Tuple[str, ...] = ("index", "etf", "stock", "industry")
#: The TREND curves' scopes (2026-12-16) — the ones analysis.trend_days
#: classifies (industry has no trend rows: the signals tier's scopes).
TREND_SEC_TYPES: Tuple[str, ...] = ("index", "etf", "stock")
DEBT_SEC_TYPES: Tuple[str, ...] = ("debt",)
#: The margin balance left index / etf / stock on 2026-12-12 (user-
#: directed "only industry and exchange are included") — its rows there
#: stop at 2026-12-07/08, so no strategy scope reads it.
MARGIN_SEC_TYPES: Tuple[str, ...] = ("industry", "exchange")
#: The MARKET-WIDE MEAN margin curve's scopes (2026-12-17, user-
#: directed "for strategy singleton to add it to continuous kernel risk
#: as well"): the EQUITY STRATEGY scopes — the market-wide leverage
#: state rides every equity security (the same series for the whole
#: scope, joined by date); debt's yield curves carry no equity-leverage
#: reading.
MARGIN_MEAN_SEC_TYPES: Tuple[str, ...] = ("index", "etf", "stock")
#: The sec_types a strategy runs on (strategy.algo_configs' CHECK).
STRATEGY_SEC_TYPES: Tuple[str, ...] = ("index", "etf", "stock", "debt")

#: The position dim — the one dim with no source curve.
POSITION_DIM: str = "position"

#: The valuation types whose HIGH end is the CHEAP end (a wide spread /
#: a fat premium = the security cheap): everything but the PE and the
#: PE ratio, whose high end is expensive.
HIGH_IS_CHEAP = frozenset(
    VALUATION_TYPE_CODE[name]
    for name in ("spread_treasury", "spread_policy",
                 "equity_bond_premium", "bond_equity_premium")
)

#: The default valuation curve of a v8–v10 block with no code set: the
#: raw PE (``valuation_type`` 0) — the one curve every equity scope
#: publishes daily.
DEFAULT_VALUATION_TYPE: int = VALUATION_TYPE_CODE["pe"]

#: The default valuation curve where the PE does not exist: the debt
#: scopes read the yield's spread to the OMO policy rate (HIGH = the
#: yield stretched vs policy = the bond cheap) — the spread every debt
#: series carries.
_DEFAULT_VALUATION_TYPE_BY_SEC_TYPE: Dict[str, int] = {
    "debt": VALUATION_TYPE_CODE["spread_policy"],
}

#: The default risk curve of a v8–v10 block with no code set: the
#: roof/floor family's trailing-year range position.
DEFAULT_RISK_TYPE: int = RISK_TYPE_CODE["roof_floor_gap"]
DEFAULT_RISK_SUB_TYPE: int = RISK_SUB_TYPE_CODE["range_position_252d"]


class ContinuousDimSpec(NamedTuple):
    """One DIM of the continuous kernels: a continuous daily series and
    the rule that turns it into a tilt.

    ``direction`` is the sign convention — +1: a HIGH score favours
    holding (scales the BUY up and the SELL down); -1: a HIGH score
    favours reducing. The tilt is ``direction × weight × score`` in that
    exact operation order (the compiled twin computes the same chain).
    The POSITION dim is the exception — its rule is the light side only
    (``weight × min(score, 0)``; its ``direction`` names its active
    side's sign, never a formula the blend applies — the walk computes
    the term itself and :func:`...continuous.dim_tilt` is the evidence
    builder's one arithmetic for every dim).
    ``rank_col`` is the frame column the fetch carries the series' as-of
    own-history rank in (None for the position dim — its level comes out
    of the book walk). ``index`` is the registry position — the order
    the tilts accumulate in. ``market_wide`` — None for a per-code
    curve (the default; the fetch reads the run scope's own codes); a
    ``(storage sec_type, storage code)`` pair for a MARKET-WIDE curve:
    ONE series every code of the scope reads by date (the first of its
    kind — risk.margin.exchange_mean, the two exchanges' mean margin
    balance, stored at the exchange scope's 'MEAN' code)."""

    name: str
    family: str
    direction: float
    valuation_type: Optional[int]
    risk_type: Optional[int]
    risk_sub_type: Optional[int]
    rank_col: Optional[str]
    reads: str
    sec_types: Tuple[str, ...]
    index: int
    market_wide: Optional[Tuple[str, str]] = None


def _rank_col(name: str) -> str:
    """The frame column of a curve dim's as-of rank."""
    return RANK_COL_PREFIX + name.replace(".", "_")


def _valuation(name: str, reads: str, sec_types: Tuple[str, ...],
               index: int) -> ContinuousDimSpec:
    dim = f"valuation.{name}"
    return ContinuousDimSpec(
        name=dim, family=VALUATION_FAMILY, direction=1.0,
        valuation_type=VALUATION_TYPE_CODE[name],
        risk_type=None, risk_sub_type=None, rank_col=_rank_col(dim),
        reads=reads, sec_types=sec_types, index=index)


def _risk(type_name: str, sub_name: str, reads: str,
          sec_types: Tuple[str, ...], index: int,
          market_wide: Optional[Tuple[str, str]] = None
          ) -> ContinuousDimSpec:
    dim = f"risk.{type_name}.{sub_name}"
    return ContinuousDimSpec(
        name=dim, family=RISK_FAMILY, direction=-1.0,
        valuation_type=None, risk_type=RISK_TYPE_CODE[type_name],
        risk_sub_type=RISK_SUB_TYPE_CODE[sub_name], rank_col=_rank_col(dim),
        reads=reads, sec_types=sec_types, index=index,
        market_wide=market_wide)


#: THE REGISTRY — every continuous dim, in the order its family's tilt
#: accumulates: the valuation curves by their type code, the risk curves
#: by (risk type, risk sub type) codes, the position last. A curve dim's
#: name is its substrate key (``valuation.<type>``,
#: ``risk.<type>.<sub type>``); adding a curve is one entry here.
CONTINUOUS_DIMS: Tuple[ContinuousDimSpec, ...] = (
    _valuation("pe", "the PE, own-history percentile rank (high = dear)",
               EQUITY_SEC_TYPES, 0),
    _valuation(
        "spread_treasury",
        "the yield's spread to the CGB curve, own-history rank (high = cheap)",
        DEBT_SEC_TYPES, 1),
    _valuation(
        "spread_policy",
        "the yield's spread to the OMO policy rate, own-history rank "
        "(high = cheap)", DEBT_SEC_TYPES, 2),
    _valuation(
        "pe_ratio",
        "the PE vs the SSE Composite's PE, own-history rank (high = dear)",
        EQUITY_SEC_TYPES, 3),
    _valuation(
        "equity_bond_premium",
        "the equity-bond premium 股债性价比 (100/PE − the 10Y CGB yield), "
        "own-history rank (high = cheap)", EQUITY_SEC_TYPES, 4),
    _valuation(
        "bond_equity_premium",
        "the reverse premium 债股性价比 (the yield − the SSE Composite's "
        "earnings yield), own-history rank (high = cheap)",
        DEBT_SEC_TYPES, 5),
    _risk(
        "margin", "balance",
        "the margin financing balance 融资余额 (EMA6), own-history rank "
        "(high = the leveraged end)", MARGIN_SEC_TYPES, 6),
    _risk(
        "margin", "exchange_mean",
        "the MARKET-WIDE MEAN of the two exchanges' margin financing "
        "balances 融资余额 (the arithmetic mean of the SS and SZ official "
        "totals on the dates both publish, EMA6), own-history rank "
        "(high = the market's leveraged end) — the FIRST market-wide "
        "dim: ONE series every equity code reads by date (stored at the "
        "exchange scope's 'MEAN' code, 2026-12-17)",
        MARGIN_MEAN_SEC_TYPES, 7,
        market_wide=("exchange", "MEAN")),
    *(_risk(
        "roof_floor_gap", f"slope_{days}d",
        f"the pace off the active extreme of the {days}-session roof/floor "
        "range (% per session), own-history rank (high = climbing fastest)",
        EQUITY_SEC_TYPES, 8 + k)
      for k, days in enumerate((60, 120, 252, 504))),
    *(_risk(
        "roof_floor_gap", f"range_position_{days}d",
        f"the close's position inside its {days}-session roof/floor close "
        "range (%), own-history rank (high = at the roof)",
        EQUITY_SEC_TYPES, 12 + k)
      for k, days in enumerate((60, 120, 252, 504))),
    _risk(
        "trend", "leg_monotone",
        "the current rise/fall trend leg's monotonicity (Kaufman "
        "efficiency 0..1, from the leg's 3rd day), own-history rank "
        "(high = a long, strongly monotone leg — the trend-extended "
        "reading; its top-20% zone measured era-stable on the "
        "underlying but era-UNSTABLE as a fired-event scaler, so the "
        "dim ships at weight 0 — a trainer coordinate, never a default)",
        TREND_SEC_TYPES, 16),
    ContinuousDimSpec(
        name=POSITION_DIM, family=POSITION_FAMILY, direction=1.0,
        valuation_type=None, risk_type=None, risk_sub_type=None,
        rank_col=None,
        reads=("the strategy's own held position against its rolling "
               "reference (high = heavy) — its LIGHT side only: a book "
               "below the middle of the range tilts away from holding, "
               "a heavy book adds nothing"),
        sec_types=STRATEGY_SEC_TYPES, index=17),
)

_DIM_BY_NAME: Dict[str, ContinuousDimSpec] = {
    spec.name: spec for spec in CONTINUOUS_DIMS}


def dim_of(name: str) -> Optional[ContinuousDimSpec]:
    """The registry entry of a dim name — None for an unregistered name
    (an unknown dim in a stored payload reads inert, never a crash)."""
    return _DIM_BY_NAME.get(name)


def dims_for(sec_type: str) -> Tuple[ContinuousDimSpec, ...]:
    """Every dim ``sec_type``'s pipelines publish, in registry order."""
    return tuple(spec for spec in CONTINUOUS_DIMS
                 if sec_type in spec.sec_types)


def score_dims_for(sec_type: str) -> Tuple[ContinuousDimSpec, ...]:
    """The CURVE dims of ``sec_type`` — the ones the fetch reads a rank
    column for (the position dim is left out: it has no source)."""
    return tuple(spec for spec in dims_for(sec_type)
                 if spec.rank_col is not None)


def valuation_dim_name(valuation_type: int) -> str:
    """The valuation dim of a ``valuation_type`` code."""
    return f"valuation.{_label_of(VALUATION_TYPE_CODE, valuation_type)}"


def risk_dim_name(risk_type: int, risk_sub_type: int) -> str:
    """The risk dim of a ``(risk_type, risk_sub_type)`` code pair."""
    return (f"risk.{_label_of(RISK_TYPE_CODE, risk_type)}."
            f"{_label_of(RISK_SUB_TYPE_CODE, risk_sub_type)}")


def _label_of(codes: Dict[str, int], code: int) -> str:
    for label, value in codes.items():
        if value == code:
            return label
    raise ValueError(f"unknown label code {code!r}")


def legacy_valuation_dim(valuation_type: Optional[int],
                         sec_type: Optional[str]) -> str:
    """The valuation dim a v8–v10 block names — its own code, else the
    scope's default (the raw PE on the equity scopes, the policy-rate
    spread on debt)."""
    wanted = (
        valuation_type if valuation_type is not None
        else _DEFAULT_VALUATION_TYPE_BY_SEC_TYPE.get(
            sec_type or "", DEFAULT_VALUATION_TYPE))
    return valuation_dim_name(wanted)


def legacy_risk_dim(risk_type: Optional[int],
                    risk_sub_type: Optional[int]) -> str:
    """The risk dim a v8–v10 block names — its own codes, else the
    default (the roof/floor range position of the trailing year)."""
    return risk_dim_name(
        risk_type if risk_type is not None else DEFAULT_RISK_TYPE,
        risk_sub_type if risk_sub_type is not None
        else DEFAULT_RISK_SUB_TYPE)


__all__ = [
    "CONTINUOUS_DIMS",
    "ContinuousDimSpec",
    "DEFAULT_RISK_SUB_TYPE",
    "DEFAULT_RISK_TYPE",
    "DEFAULT_VALUATION_TYPE",
    "HIGH_IS_CHEAP",
    "POSITION_DIM",
    "dim_of",
    "dims_for",
    "legacy_risk_dim",
    "legacy_valuation_dim",
    "risk_dim_name",
    "score_dims_for",
    "valuation_dim_name",
]
