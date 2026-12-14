"""The valuation RULES (analysis.analysis_signals.valuation.rules) — the rule layer of the
Signals Valuation page, modelled on the signal tier's rules
(analysis_signals.signal_rules carries ``rule_entry`` + a JSON document
+ params per rule cell).

A valuation RULE is a (valuation_type, valuation_sub_type) pair — the
page's TYPE pick selects the family, the SUB TYPES under it are its
rules — and EVERY RULE HAS A VALUATION CURVE: the document's ``curve``
names the series the chart draws for the rule (which column of
analysis_signals.valuation it reads, its unit, its chart axis and its series
label). A type with several rules draws several curves. The page is
modelled on Short-Term Movs: the rules sit ABOVE the chart, the
performance history BELOW it.

  valuation_type      — static.label_dim 'valuation_type' (0 pe / 1
                        spread_treasury / 2 spread_policy): WHICH
                        valuation measure the rule reads.
  valuation_sub_type  — static.label_dim 'valuation_sub_type'
                        (0 level): WHICH RULE under the type. ``level``
                        is the type's raw level curve.

VALUATION DOES NOT TRIGGER BUY/SELL (2026-12-06, user-directed
"valuation does not trigger buy/sell, replace action with side to
cheap/expensive"): a rule's reading carries two SIDES — cheap /
expensive — stated by the document's ``reading`` (never inverted: PE's
LOW end is cheap, a spread's HIGH end is the WIDE spread = the bond
cheap).

The page carries NO PARAMETER INPUT (2026-12-06, user-directed): the
per-security parameter editor was removed, and the forecast evaluation
adapts no parameter — it is a FIXED definition carried in the document's
``evaluation`` (no per-code params row is written). AS A START THE RULES
SHIP WITH NONE ("for typical PE valuation, just set none param as a
start"): the general row's params is {} — the PE rule is its level curve
and nothing else.

THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE — ON TWO TARGET
CURVES, AT A MONTH-END STRIDE (2026-12-06, user-directed "for evaluation,
let do 1y, 2y, 3y, 5y forecast the highs and lows", then "there are two
modes: with or without benchmark, pe is without benchmark, but debt some
of which are compared against treasury, so need do the offset, in short,
just evaluate the curve highs/lows even if it is based on benchmark
offset, rather than src underlying movement curves" and "for performance
history, by default show the latest date run, do evaluation with a
stride of month end, show as a list of 1,2,3,5y highs and lows"; 2026-12-07
"add another dim for underlying curve not pe no benchmark the curve 1,2,3,
5 year highs and lows", then "the run history per date should have
forecast to future 1,2,3,5y", "remove legacy lookback implementation, the
history run is for on a history date to do forecast" and "ok to set empty
if less than one month"). A RUN stands on a date D — each month's last
row of the rule's own curve — and states, per TARGET and horizon, the
HIGH and the LOW the target curve reaches over the NEXT horizon rows
after D, as a change vs the level at D: realized once the horizon has
elapsed, the extremes so far (live) before that, EMPTY while fewer than
MIN_ROWS (one month) of rows follow D. Valuation does not trigger
buy/sell: a rule's reading carries two SIDES — cheap / expensive — and a
run only records which side was in force at D (the date's own trailing
rank inside a side's zone). The zone-entry statistics the evaluation
carried before (each side's matured entries with their count / mean /
median / quartiles — a look BACK at the curve's past) were REMOVED
2026-12-07: no measure looks back. The TARGET dim names the measured
curve:

  target 0 curve       the rule's own valuation curve — a no-benchmark
                       curve (the PE level) and a benchmark-offset curve
                       (a spread: credit yield minus treasury, yield
                       minus the policy rate) measured alike, as a
                       change vs the date (a pct change of the level
                       for a ratio curve, a bp change for a spread).
  target 1 underlying  the security's UNDERLYING movement curve, NO
                       benchmark (never the PE itself; on debt the
                       offset is never re-applied): the raw close level
                       (index / the industry composite) or the chain of
                       the source-published daily changes (etf / stock)
                       on equity as a % change; the series' raw yield in
                       bp on debt. The run dates stay the rule's own
                       curve's — the underlying rides the curve's row
                       grid.

analysis.analysis_signals.valuation.evaluation (ValuationEvaluation) measures both
targets into analysis_signals.valuation_performance — the run history; the page
shows the latest date's run by default.

Class-first: every document is a pydantic model (validated at build,
serialized with model_dump at the write boundary — never a loose dict
riding the compute)."""
from __future__ import annotations

import json
from typing import Literal, Optional

from pydantic import BaseModel, Field

from _common.labels import (
    SEC_TYPE_CODE,
    VALUATION_HORIZON_CODE,
    VALUATION_SUB_TYPE_CODE,
    VALUATION_TYPE_CODE,
)
from _common.log_setup import setup_logging
from _common.sql_writes import render_sql_write

logger = setup_logging("valuation")

RULES_TABLE = "analysis_signals.valuation_rules"
PERFORMANCE_TABLE = "analysis_signals.valuation_performance"

# The general rule's code key (never a real security code — '*' cannot be
# an index / ETF / stock / industry id or a '<curve>_<tenor>' series).
GENERAL_CODE = "*"

# --- the forecast's definition (the rule document's definition) -------------
# The FORECAST HORIZONS: rows of the curve after the run's date over which
# the forward high / low are measured (252 rows = the repo's
# one-year-of-rows convention), keyed by the static.label_dim
# 'valuation_horizon' label in code order.
HORIZON_ROWS: dict[str, int] = {"1y": 252, "2y": 504, "3y": 756, "5y": 1260}
# Each SIDE is the outer ZONE_FRAC of the date's own-history trailing rank
# (analysis.valuation.pct_rank) at the rule's cheap end / at the other end
# — the side IN FORCE on a run's date.
ZONE_FRAC = 0.10
# THE ONE-MONTH MINIMUM: a run's forecast is stated only once at least
# this many curve rows follow its date (21 = the 1y horizon's 252 rows /
# 12 — one month of rows); below it the run reads EMPTY
# (user-directed 2026-12-07 "ok to set empty if less than one month" — the
# newest month end has only a few rows after it).
MIN_ROWS: int = HORIZON_ROWS["1y"] // 12
# The forecast's measures — the analysis.valuation_performance columns.
MEASURES = ["fwd_high", "fwd_low", "fwd_rows"]

# The rules ship with NO params as a start (see the module docstring).
NO_PARAMS: dict[str, object] = {}

_NO_PARAMS_NOTE = (
    "No parameter as a start: the rule's params are empty — the forecast "
    "evaluation adapts none (it is fixed in the rule document); the page "
    "carries no parameter input."
)

# The expectation's shared clauses (the high / the low / the two modes /
# why no direction / the run stride).
_EXPECTATION_COMMON: dict[str, str] = {
    "high": ("the highest the TARGET curve reaches over the horizon's "
             "rows after the date — a pct change of the level vs the "
             "date for a ratio curve / a price chain, a bp change for a "
             "spread / a raw yield"),
    "low": ("the lowest the TARGET curve reaches over the horizon's "
            "rows after the date (the same units)"),
    "benchmark": (
        "two modes, measured alike: the curve target is the rule's own "
        "curve — a no-benchmark curve (a PE level) or a benchmark-offset "
        "curve (a yield spread: the offset is already in the curve); the "
        "UNDERLYING target is the security's movement curve with NO "
        "benchmark at all"),
    "why": ("valuation does not trigger buy/sell — a run states the two "
            "extremes the target curve reaches after its date and records "
            "which side was in force there, never a direction"),
    "stride": ("a run at a month-end stride — standing on each month's "
               "last row of the curve, the forecast is the forward window "
               "from that date; it stays empty until one month of rows "
               "has passed"),
}
# What an extreme means to a side, by (change unit, side).
_PROMISE: dict[tuple[str, str], str] = {
    ("pct", "cheap"): (
        "the cheap side (a LOW PE) — the forward HIGH of the curve is "
        "the re-rating this side buys, the forward LOW the further "
        "de-rating still paid while cheap"),
    ("pct", "expensive"): (
        "the expensive side (a HIGH PE) — the forward LOW of the curve "
        "is the de-rating this side carries, the forward HIGH the last "
        "stretch of the re-rating"),
    ("bp", "cheap"): (
        "the cheap side (a WIDE spread) — the forward LOW of the curve "
        "is the upside this side buys (the spread compressing: the bond "
        "rallies), the forward HIGH the adverse widening"),
    ("bp", "expensive"): (
        "the expensive side (a TIGHT spread) — the forward HIGH of the "
        "curve is the downside this side carries (the spread widening: "
        "the bond sells off), the forward LOW the last of the "
        "compression"),
}
# The UNDERLYING target's expectation clause, by change unit — what the
# security's own movement curve is per scope (2026-12-07, user-directed
# "add another dim for underlying curve not pe no benchmark the curve
# 1,2,3,5 year highs and lows").
_UNDERLYING_CLAUSE: dict[str, str] = {
    "pct": (
        "the second target, the security's own movement curve, no "
        "benchmark: the raw close level (index; the industry composite "
        "mean_close) or the chain of the source-published daily changes "
        "(etf / stock — split- and dividend-robust) — the extremes are "
        "the movement's highs and lows, a % change vs the date"),
    "bp": (
        "the second target, the series' RAW yield (the curve the spread "
        "was offset from — the credit yield, the treasury yield on cgb), "
        "no benchmark offset re-applied — the extremes are the yield's "
        "highs and lows, a bp change vs the date"),
}
# What the 2026-12-06 studies measured ON THE CURVE ITSELF at these zones
# (the outer 10% of the rank), stated per change unit — never dressed.
_STUDY_NOTE: dict[str, str] = {
    "pct": (
        "Measured on the PE curve itself (the no-benchmark mode), on each "
        "security's own history at these zones, the outer 10% of the rank "
        "(2026-12-06 study): from a cheap (low-PE) reading the curve's "
        "forward high beat the expensive side's in ~64% of indices at 1y, "
        "~79% at 2y, ~93% at 3y and ~95% at 5y, and the expensive side's "
        "forward low sat below the cheap side's in ~56% / ~80% / 100% / "
        "100% (for the high: ETF ~80% to 100%, stock ~80% to ~98%, "
        "industry ~63% to ~95%). The two sides overlap at 1y and separate "
        "as the horizon grows — both extremes are forecast for both sides. "
        "The 5y evidence spans the first ~2 years of a 2020-start history "
        "(76 indices, 18 ETFs, 337 stocks, 20 industries with matured "
        "entries on both sides)."
    ),
    "bp": (
        "Measured on each spread curve itself (the benchmark-offset mode: "
        "credit yield minus treasury, yield minus the policy rate), on "
        "each series' own history at these zones, the outer 10% of the "
        "rank (2026-12-06 study): the curves mean-revert from 1y — the "
        "cheap (wide) side's forward low is deeper than the tight side's "
        "in ~90-100% of series and the tight side's forward high higher "
        "in 100% (policy spreads 100% / 100% from 1y). The 5y evidence is "
        "too thin to measure (a 2020-start history leaves too few series "
        "with matured entries on both sides)."
    ),
}
# The equity-bond premium's per-side expectation clauses — the cheap side
# buys the premium's COMPRESSION (the asset re-rating against the other:
# the equity rallying its earnings yield down / the bond's yield falling),
# the expensive side carries the WIDENING — never dressed as a direction.
_PREMIUM_PROMISE: dict[str, dict[str, str]] = {
    "equity_bond_premium": {
        "cheap": (
            "the cheap side (a HIGH premium — the earnings yield "
            "stretches over the 10Y treasury = equities cheap vs bonds) "
            "— the forward LOW of the curve is the compression this side "
            "buys (equities re-rating against bonds), the forward HIGH "
            "the adverse further widening"),
        "expensive": (
            "the expensive side (a LOW / negative premium — bonds "
            "favored) — the forward HIGH of the curve is the widening "
            "this side carries (equities de-rating against bonds), the "
            "forward LOW the last of the compression"),
    },
    "bond_equity_premium": {
        "cheap": (
            "the cheap side (a HIGH premium — the yield stretches over "
            "the SSE Composite's earnings yield = the bond cheap vs "
            "equities) — the forward LOW of the curve is the compression "
            "this side buys (the bond re-rating against equities), the "
            "forward HIGH the adverse further widening"),
        "expensive": (
            "the expensive side (a LOW / negative premium — equities "
            "favored) — the forward HIGH of the curve is the widening "
            "this side carries (the bond selling off against equities), "
            "the forward LOW the last of the compression"),
    },
}
# The premium curves' benchmark-offset clause (the ``benchmark`` key of
# the expectation) — the offset leg differs per arm of the metric.
_PREMIUM_BENCHMARK_CLAUSE: dict[str, str] = {
    "equity_bond_premium": (
        "two modes, measured alike: the curve target is the rule's own "
        "curve, which ALREADY carries its offset (the 10Y treasury yield "
        "subtracted from the earnings yield — a second offset would "
        "double-count it); the UNDERLYING target is the security's "
        "movement curve with NO benchmark at all"),
    "bond_equity_premium": (
        "two modes, measured alike: the curve target is the rule's own "
        "curve, which ALREADY carries its offset (the SSE Composite's "
        "earnings yield subtracted from the raw yield — a second offset "
        "would double-count it); the UNDERLYING target is the series' "
        "raw yield with NO benchmark at all"),
}
# What the 2026-12-07 history run measured ON THE PREMIUM CURVES
# THEMSELVES at these zones (the outer 10% of the rank; matured month-end
# entries on both sides per security; cheap = the HIGH-premium end on
# both arms), stated per rule — never dressed. The study:
# temp_scripts/study_erp_performance_2026-12-07.py.
_PREMIUM_STUDY_NOTE: dict[str, str] = {
    "equity_bond_premium": (
        "Measured on the premium curve itself (the 2026-12-07 history "
        "run, matured month-end entries on both sides, the outer 10% of "
        "the rank): from a cheap (HIGH-premium) reading the curve's "
        "forward LOW — the compression this side buys — ran deeper than "
        "the expensive side's in ~97% of the 381 securities at 1y, ~98% "
        "at 2y, ~99% at 3y and ~95% at 5y, and the expensive side's "
        "forward high exceeded the cheap side's in ~69% / ~79% / ~91% / "
        "100% (median 1y extremes: cheap +132/-162 bp vs expensive "
        "+182/-30 bp; 237 stocks / 86 industries / 42 indices / 16 "
        "ETFs). The compression after a cheap reading is the dominant, "
        "consistent reading; the two sides' highs separate as the "
        "horizon grows."
    ),
    "bond_equity_premium": (
        "Measured on the reverse-premium curve itself (the 2026-12-07 "
        "history run, matured month-end entries on both sides, the "
        "outer 10% of the rank): the expensive (LOW-premium) side's "
        "forward high exceeded the cheap side's in 100% of the 239 "
        "series at both 1y and 2y, and the cheap (HIGH-premium) side's "
        "forward low ran deeper than the expensive side's in ~78% at 1y "
        "and ~90% at 2y (median 1y extremes: cheap +44/-90 bp vs "
        "expensive +135/-78 bp). No series carries matured entries on "
        "both sides at 3y yet (the rank's 404-row warm-up on a 2020- "
        "start history leaves too few eligible month ends) — the "
        "measure extends as the history grows."
    ),
}


class CurveSpec(BaseModel):
    """THE VALUATION CURVE of a rule — the series the chart draws for it.

    ``source`` is the analysis.valuation column the curve reads
    (``value`` = the raw level, ``pct_rank`` = the own-history trailing
    percentile); ``unit`` / ``axis`` place the curve on the chart (a
    level curve on the left axis, a percentile curve on the right one —
    so several rules of different scales read together);
    ``label`` is the chart series name (the legend)."""

    source: Literal["value", "pct_rank"]
    unit: Literal["ratio", "bp", "percentile"]
    axis: Literal["left", "right"]
    label: str


class ReadingSpec(BaseModel):
    """How the curve's two ends read — stated, never inverted: for PE the
    LOW end is cheap; for the debt spreads the HIGH end is the WIDE
    spread = the bond cheap. A side is a READING, never a trigger."""

    cheap_end: Literal["low", "high"]
    note: str


class UnderlyingSpec(BaseModel):
    """The forecast's SECOND target dim (2026-12-07, user-directed "add
    another dim for underlying curve not pe no benchmark the curve 1,2,3,
    5 year highs and lows"): the security's UNDERLYING movement curve,
    measured with the same horizons and month-end stride as the curve
    target but with NO benchmark — never the PE itself, and on debt the
    spread's benchmark offset is never re-applied (the raw yield is the
    underlying). ``change_unit`` matches the rule's curve unit (``pct``
    on equity — the movement is a % change whether the scope rides a raw
    level or a change chain; ``bp`` on debt — the raw yield rides in
    bp)."""

    target: Literal["underlying"] = "underlying"
    benchmark: None = None
    change_unit: Literal["pct", "bp"]
    note: str


class EvaluationSpec(BaseModel):
    """How the reading is EVALUATED — the DATED FORECAST RUNS behind
    analysis.valuation_performance: a run stands on a date and states,
    per horizon and TARGET, the HIGH and the LOW the target curve reaches
    after it.

    ``target`` is the primary measured curve (``curve`` — the rule's own
    valuation curve); ``benchmark`` names that curve's mode — ``None`` =
    the no-benchmark curve (PE), ``"treasury"`` / ``"policy"`` = a curve
    that already carries a benchmark offset (a yield spread),
    ``"earnings_yield"`` = offset against the SSE Composite's earnings
    yield (the debt-side reverse premium);
    ``change_unit`` is how an extreme is stated vs the date (``pct`` of
    the level for a ratio curve, ``bp`` for a spread); ``stride`` the
    run cadence (``month_end``); ``horizons_rows`` the forecast horizons
    in rows keyed by their static.label_dim 'valuation_horizon' label;
    ``zone_frac`` the outer fraction of the own-history trailing rank
    each side occupies (the side in force on a date); ``min_rows`` the
    rows that must follow a date before its forecast is stated (one
    month — below it the run is empty). ``underlying`` is the SECOND
    target dim (the security's movement curve, no benchmark —
    UnderlyingSpec); None never ships (every rule carries it)."""

    kind: Literal["forward_extremes"] = "forward_extremes"
    target: Literal["curve"] = "curve"
    benchmark: Optional[Literal["treasury", "policy", "earnings_yield"]] = None
    change_unit: Literal["pct", "bp"]
    stride: Literal["month_end"] = "month_end"
    horizons_rows: dict[str, int] = Field(
        default_factory=lambda: dict(HORIZON_ROWS), min_length=1)
    zone_frac: float = Field(default=ZONE_FRAC, gt=0.0, lt=0.5)
    min_rows: int = Field(default=MIN_ROWS, ge=1)
    underlying: UnderlyingSpec
    expectation: dict[str, str]
    measures: list[str]
    note: str


class ValuationRule(BaseModel):
    """One valuation rule document (JSON) — a (valuation_type,
    valuation_sub_type) pair with its curve, its reading and its
    evaluation."""

    valuation_type: str
    valuation_sub_type: str
    # the one-sentence knowledge line (the rules panel's meaning)
    meaning: str
    curve: CurveSpec
    reading: ReadingSpec
    evaluation: EvaluationSpec
    note: str

    def side_zone(self, side: str) -> tuple[float, float]:
        """The [lo, hi] band of the own-history rank (0..1) a date's
        trailing rank must sit in for ``side`` to be IN FORCE there — the
        outer ``zone_frac`` at the cheap end (the document's
        ``reading.cheap_end``) for cheap, at the other end for
        expensive."""
        z = self.evaluation.zone_frac
        at_low = (side == "cheap") == (self.reading.cheap_end == "low")
        return (0.0, z) if at_low else (1.0 - z, 1.0)

    def horizon_code(self, horizon_label: str) -> int:
        """A horizon label's static.label_dim 'valuation_horizon' code."""
        return VALUATION_HORIZON_CODE[horizon_label]

    @property
    def sub_type_label(self) -> str:
        """The rule's sub-type label — the duck-typed contract the
        shared ForwardExtremesStep reads across rule families (valuation
        and the risks twin)."""
        return self.valuation_sub_type


# -- the rules: one level rule per valuation type ---------------------------

def _evaluation(change_unit: Literal["pct", "bp"],
                benchmark: Optional[Literal["treasury", "policy"]],
                ) -> EvaluationSpec:
    """The forecast evaluation of one rule: the curve itself as the
    primary target PLUS the underlying movement curve as the second dim
    (no benchmark), every horizon, the side in force read on the rule's
    own cheap end, a run at each month end that needs one month of rows
    before it states a forecast."""
    return EvaluationSpec(
        benchmark=benchmark,
        change_unit=change_unit,
        underlying=UnderlyingSpec(
            change_unit=change_unit,
            note=_UNDERLYING_CLAUSE[change_unit],
        ),
        expectation={
            **_EXPECTATION_COMMON,
            "cheap": _PROMISE[(change_unit, "cheap")],
            "expensive": _PROMISE[(change_unit, "expensive")],
            "underlying": _UNDERLYING_CLAUSE[change_unit],
        },
        measures=list(MEASURES),
        note=_STUDY_NOTE[change_unit],
    )


def _premium_evaluation(benchmark: Literal["treasury", "earnings_yield"],
                        premium_type: str,
                        underlying_unit: Literal["pct", "bp"],
                        ) -> EvaluationSpec:
    """The forecast evaluation of one EQUITY-BOND PREMIUM rule (the
    metric's arm of 股债性价比): the premium curve (bp — the offset leg is
    already in it) as the primary target, the underlying movement curve
    with NO benchmark as the second dim — its own change unit (the
    equity scopes' % movement, the debt raw yield's bp), every horizon,
    the side in force read at the curve's cheap HIGH end, a run at each
    month end that needs one month of rows before it states a
    forecast."""
    return EvaluationSpec(
        benchmark=benchmark,
        change_unit="bp",
        underlying=UnderlyingSpec(
            change_unit=underlying_unit,
            note=_UNDERLYING_CLAUSE[underlying_unit],
        ),
        expectation={
            **_EXPECTATION_COMMON,
            "benchmark": _PREMIUM_BENCHMARK_CLAUSE[premium_type],
            "cheap": _PREMIUM_PROMISE[premium_type]["cheap"],
            "expensive": _PREMIUM_PROMISE[premium_type]["expensive"],
            "underlying": _UNDERLYING_CLAUSE[underlying_unit],
        },
        measures=list(MEASURES),
        note=_PREMIUM_STUDY_NOTE[premium_type],
    )


_LEVEL_RULES: dict[str, ValuationRule] = {
    "pe": ValuationRule(
        valuation_type="pe",
        valuation_sub_type="level",
        meaning=("The raw price-to-earnings ratio (analysis.pe): what the "
                 "market pays for one unit of the security's earnings — "
                 "the typical PE valuation."),
        curve=CurveSpec(source="value", unit="ratio", axis="left",
                        label="PE"),
        reading=ReadingSpec(
            cheap_end="low",
            note=("A LOW pe is the cheap side of the curve; a HIGH pe the "
                  "expensive side."),
        ),
        evaluation=_evaluation("pct", None),
        note=_NO_PARAMS_NOTE,
    ),
    "pe_ratio": ValuationRule(
        valuation_type="pe_ratio",
        valuation_sub_type="level",
        meaning=("The PE ratio against the SSE Composite benchmark "
                 "(analysis.pe_ratio — the security's raw PE over 000001's "
                 "raw PE on the same date, imported verbatim): relative "
                 "valuation vs the broad market, scale-free across "
                 "securities whose raw PE magnitudes differ. Above 1 the "
                 "market pays more per unit of this security's earnings "
                 "than for the composite's; below 1 less. The series is "
                 "weekly-cadenced — a ratio row needs the benchmark leg's "
                 "PE too."),
        curve=CurveSpec(source="value", unit="ratio", axis="left",
                        label="PE ratio"),
        reading=ReadingSpec(
            cheap_end="low",
            note=("A LOW ratio is the cheap side of the curve (cheaper "
                  "than the benchmark than it usually is); a HIGH ratio "
                  "the expensive side (richer than the benchmark)."),
        ),
        # benchmark None ON PURPOSE: the ratio ALREADY embeds the
        # benchmark comparison — a second offset would double-count it
        # (the spread rules' treasury/policy benchmark is the exact
        # contrast: their curve is built by the offset, this one ships
        # with it).
        evaluation=_evaluation("pct", None),
        note=_NO_PARAMS_NOTE,
    ),
    "spread_treasury": ValuationRule(
        valuation_type="spread_treasury",
        valuation_sub_type="level",
        meaning=("The credit curve's yield MINUS the same-tenor treasury "
                 "yield, in basis points (stats.debt_credit_curve."
                 "spread_pct): how much extra yield the credit bond pays "
                 "over the risk-free curve of the same tenor. The treasury "
                 "curve itself has no series (no spread to itself)."),
        curve=CurveSpec(source="value", unit="bp", axis="left",
                        label="Spread vs treasury"),
        reading=ReadingSpec(
            cheap_end="high",
            note=("A HIGH spread is the WIDE spread = the bond CHEAP side "
                  "of the curve; a LOW spread is tight = the bond "
                  "expensive (rich)."),
        ),
        evaluation=_evaluation("bp", "treasury"),
        note=_NO_PARAMS_NOTE,
    ),
    "spread_policy": ValuationRule(
        valuation_type="spread_policy",
        valuation_sub_type="level",
        meaning=("The series yield MINUS the OMO policy step rate P, in "
                 "basis points (the PolicyBoundStep construction): how far "
                 "the yield sits above the policy rate."),
        curve=CurveSpec(source="value", unit="bp", axis="left",
                        label="Spread vs policy"),
        reading=ReadingSpec(
            cheap_end="high",
            note=("A HIGH spread = the yield STRETCHED above policy = the "
                  "bond CHEAP side of the curve; a LOW spread = the yield "
                  "hugs the policy rate = the bond expensive (rich)."),
        ),
        evaluation=_evaluation("bp", "policy"),
        note=_NO_PARAMS_NOTE,
    ),
    "equity_bond_premium": ValuationRule(
        valuation_type="equity_bond_premium",
        valuation_sub_type="level",
        meaning=("The equity-bond premium (股债性价比): the security's "
                 "earnings yield (100 / PE) MINUS the 10Y ChinaBond "
                 "treasury yield (stats.debt_treasury's cb_10y — the "
                 "debt-analytics equity-premium step's risk-free leg), in "
                 "basis points. HIGH = equities cheap relative to bonds "
                 "(the sell-side 股债收益差 reading); LOW / negative = "
                 "bonds favored. Rows exist where BOTH the PE and the "
                 "10Y yield publish."),
        curve=CurveSpec(source="value", unit="bp", axis="left",
                        label="Equity-bond premium"),
        reading=ReadingSpec(
            cheap_end="high",
            note=("A HIGH premium = equities CHEAP vs bonds (the cheap "
                  "side of the curve); a LOW / negative premium = bonds "
                  "favored = the expensive side."),
        ),
        # benchmark "treasury": the curve ALREADY embeds the treasury
        # offset (like the spread rules) — a second offset would
        # double-count it. The UNDERLYING rides the equity scopes'
        # movement curve, so its change unit stays the equity pct (the
        # evaluation measures each target in its own unit).
        evaluation=_premium_evaluation("treasury", "equity_bond_premium",
                                       "pct"),
        note=_NO_PARAMS_NOTE,
    ),
    "bond_equity_premium": ValuationRule(
        valuation_type="bond_equity_premium",
        valuation_sub_type="level",
        meaning=("The REVERSE equity-bond premium (债股性价比): the "
                 "series' raw yield MINUS the SSE Composite's (000001) "
                 "earnings yield (100 / its PE), in basis points — how "
                 "much more the bond pays than equities earn. HIGH = the "
                 "bond cheap relative to equities; LOW / negative = "
                 "equities favored. Rows exist where BOTH the yield and "
                 "the benchmark PE publish."),
        curve=CurveSpec(source="value", unit="bp", axis="left",
                        label="Bond-equity premium"),
        reading=ReadingSpec(
            cheap_end="high",
            note=("A HIGH premium = the bond CHEAP vs equities (the "
                  "cheap side of the curve); a LOW / negative premium = "
                  "equities favored = the expensive side."),
        ),
        # benchmark "earnings_yield": the offset leg is the SSE
        # Composite's earnings yield (already in the curve). The
        # UNDERLYING is the series' raw yield, in bp like the debt
        # spreads'.
        evaluation=_premium_evaluation("earnings_yield",
                                       "bond_equity_premium", "bp"),
        note=_NO_PARAMS_NOTE,
    ),
}

# The valuation types each sec_type carries a rule for.
_TYPES_BY_SEC_TYPE: dict[str, tuple[str, ...]] = {
    "etf": ("pe", "pe_ratio", "equity_bond_premium"),
    "index": ("pe", "pe_ratio", "equity_bond_premium"),
    "stock": ("pe", "pe_ratio", "equity_bond_premium"),
    "industry": ("pe", "pe_ratio", "equity_bond_premium"),
    "debt": ("spread_treasury", "spread_policy", "bond_equity_premium"),
}


def rule_of(valuation_type: str) -> ValuationRule:
    """The GENERAL rule document of a valuation type — the evaluation
    definition the evaluation step measures (the single source: the
    horizons, the zone edge, the curve's change unit and the cheap end
    live here)."""
    return _LEVEL_RULES[valuation_type]


def _row(sec_type: str, rule: ValuationRule) -> dict:
    """One GENERAL row's payload (the write boundary): the label codes,
    the rule's class name, the document and its (empty) params."""
    return {
        "sec_type": SEC_TYPE_CODE[sec_type],
        "code": GENERAL_CODE,
        "valuation_type": VALUATION_TYPE_CODE[rule.valuation_type],
        "valuation_sub_type": VALUATION_SUB_TYPE_CODE[rule.valuation_sub_type],
        "rule_entry": type(rule).__name__,
        "rules": rule.model_dump(mode="json"),
        "params": NO_PARAMS,
    }


class ValuationRules:
    """The general rule rows the pipeline writes — one per (sec_type,
    valuation_type, valuation_sub_type)."""

    @staticmethod
    def rows() -> list[dict]:
        out: list[dict] = []
        for st, types in _TYPES_BY_SEC_TYPE.items():
            for t in types:
                out.append(_row(st, rule_of(t)))
        return out

    @staticmethod
    def types_of(sec_type: str) -> tuple[str, ...]:
        """The valuation types a sec_type carries a rule for."""
        return _TYPES_BY_SEC_TYPE[sec_type]


# -- the pipeline step -------------------------------------------------------

class ValuationRulesStep:
    """Writes the GENERAL rule rows of analysis_signals.valuation_rules (the
    valuation pipeline's rule step): an idempotent per-row upsert through
    the sql_writes action file. The rule documents are all this step
    writes — the dated evaluation snapshots are ValuationEvaluation's
    (analysis.analysis_signals.valuation.evaluation); a per-code params row has a
    different key and is never touched. ``conn`` is the run's write
    connection."""

    _ACTION = "analysis/analysis_signals/valuation/rules/valuation_rules/upsert_general"

    def __init__(self, conn) -> None:
        self._conn = conn

    async def write(self) -> int:
        """Returns the number of general rule rows written."""
        rows = ValuationRules.rows()
        for row in rows:
            write = render_sql_write(
                self._ACTION,
                row["sec_type"], row["code"],
                row["valuation_type"], row["valuation_sub_type"],
                row["rule_entry"],
                json.dumps(row["rules"], ensure_ascii=False),
                json.dumps(row["params"], ensure_ascii=False),
            )
            await self._conn.execute(write.sql, *write.params)
        logger.info("[valuation:rules] %d general rule rows -> %s "
                    "(no params as a start)", len(rows), RULES_TABLE)
        return len(rows)
