"""The risk RULES (analysis.analysis_signals.risks.rules) — the rule
layer of the Signals Risks page, mirroring analysis_signals.valuation
(analysis_signals.risk_rules carries ``rule_entry`` + a JSON document +
params per rule cell).

THE SHARED RULE GRAMMAR (2026-12-14, user-directed "refactor and
simplify analysis signals risks to reference valuation rules"): the
curve / underlying / evaluation SPECS are valuation's hosted models
(analysis.analysis_signals.valuation.rules — CurveSpec /
UnderlyingSpec / EvaluationSpec, their Literals the superset of both
families' vocabularies); this module declares only what is genuinely
risks': the READING spec (the leveraged-end anchor + the per-rule side
words) and the RiskRule document itself (+ ``window_days``). Field
names are the stored JSON contract — never renamed.

A risk RULE is a (risk_type, risk_sub_type) pair — the page's TYPE pick
selects the family, the SUB TYPES under it are its rules — and EVERY
RULE HAS A RISK CURVE: the document's ``curve`` names the series the
chart draws for the rule (which column of analysis_signals.risk it
reads, its unit, its chart axis and its series label). SINCE
2026-12-12 (user-directed "under the Roof/Floor Gaps implement another
sub type for slope, keep the current range position") THE CURVE GRAIN
IS THE RULE GRAIN: analysis_signals.risk keys its rows by
(code, sec_type, date, risk_type, risk_sub_type) — each sub type its
own curve + own-history rank under its risk type.

  risk_type      — static.label_dim 'risk_type' (0 margin /
                   1 roof_floor_gap / 2 trend): WHICH risk measure the
                   rule reads.
  risk_sub_type  — static.label_dim 'risk_sub_type' (0 balance /
                   6..9 the range_position day ranges / 2..5 the slope
                   day ranges / 10 leg_monotone): WHICH RULE under the
                   type.
                   ``balance`` is the margin type's margin financing
                   balance (融资余额) curve; the ``range_position_60d``
                   / ``range_position_120d`` / ``range_position_252d``
                   / ``range_position_504d`` rules are the
                   roof_floor_gap type's close-in-range position curves
                   (2026-12-13, user-directed "for Roof/Floor Gaps ·
                   range position, also split to 60d, 120d, 252d and
                   504d to map Roof/Floor Gaps · slope" — the
                   single-window ``range_position`` sub type retired
                   with the split), and ``slope_60d`` / ``slope_120d``
                   / ``slope_252d`` / ``slope_504d`` its signed slope
                   gauges (2026-12-12, user-directed "the since extreme
                   should have multiple days, e.g., 60d, 120d, 252d,
                   2y, etc, should build as in diff sub type rules per
                   day range") — one per day range, the two families'
                   codes ascending by window and mapping 1:1: the pace
                   off the active extreme of THAT window's roof/floor
                   range, % per session, all imported from the
                   MA-Spread page's Roof/Floor Gaps read.

RISK DOES NOT TRIGGER BUY/SELL (the Valuation precedent): a rule's
reading carries two SIDES — the generic positional pair HIGH / LOW,
the outer zones of the curve's own-history rank (user-directed
2026-12-11 "in analysis signals risks, the side is only named
high/low"); what each end MEANS is stated by the document's
``reading`` (never inverted: for the margin balance the HIGH end is
the leveraged side — the stock of leveraged longs is crowded and
fragile under forced unwinds, the Margin Trends house reading in
ui.margin.trends and margin-trends-guide; for the roof/floor gap the
HIGH end is the roof-pressed side and the LOW end the floor-tested
one; for the slope the HIGH end is the steepest-climb side and the
LOW end the steepest-fall one, stated by the reading's
``side_words``).

No parameter input: the general row's params is {} — the forecast
evaluation is a FIXED definition carried in the document's
``evaluation``.

THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE — ON TWO TARGET
CURVES, AT A MONTH-END STRIDE: standing on each month's last row of the
risk curve, per TARGET (0 curve = the rule's own risk curve; 1
underlying = the security's price movement curve, no benchmark) and
horizon (1y / 2y / 3y / 5y), the forward HIGH and LOW reached over the
next horizon rows after that date as a change vs the level at it (each
rule its own change unit — a % change of the level for the margin
balance, a percentage-point move of the position / the slope), empty
while fewer than MIN_ROWS (21 = one month) follow.

Class-first: every document is a pydantic model (validated at build,
serialized with model_dump at the write boundary)."""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel

from _common.labels import (
    RISK_HORIZON_CODE,
    RISK_SUB_TYPE_CODE,
    RISK_TYPE_CODE,
    SEC_TYPE_CODE,
)
from _common.log_setup import setup_logging
from _common.sql_writes import render_sql_write
from analysis.analysis_signals.risks import config
from analysis.analysis_signals.valuation.rules import (
    CurveSpec,
    EvaluationSpec,
    GENERAL_CODE,
    HORIZON_ROWS,
    MEASURES,
    MIN_ROWS,
    NO_PARAMS,
    UnderlyingSpec,
    ZONE_FRAC,
)

logger = setup_logging("risks")

RULES_TABLE = "analysis_signals.risk_rules"
PERFORMANCE_TABLE = "analysis_signals.risk_performance"

_NO_PARAMS_NOTE = (
    "No parameter as a start: the rule's params are empty — the forecast "
    "evaluation adapts none (it is fixed in the rule document); the page "
    "carries no parameter input."
)


def _deleted_row_count(status: str) -> int:
    """asyncpg's DELETE status string ('DELETE 12') -> the row count
    (0 when the driver reports something else)."""
    try:
        return int(status.rsplit(" ", 1)[-1])
    except (ValueError, IndexError):
        return 0

_EXPECTATION_COMMON: dict[str, str] = {
    "high": ("the highest the TARGET curve reaches over the horizon's "
             "rows after the date — a % change of the level vs the "
             "date (the balance level for the curve target, the price "
             "level / chain for the underlying target)"),
    "low": ("the lowest the TARGET curve reaches over the horizon's "
            "rows after the date (the same % change units)"),
    "benchmark": (
        "no benchmark on either target: the curve target is the "
        "security's own margin financing balance (融资余额); the "
        "UNDERLYING target is the security's own price movement curve "
        "with no benchmark"),
    "why": ("risk does not trigger buy/sell — a run states the two "
            "extremes each target curve reaches after its date and "
            "records which side (high / low) was in force there, never "
            "a direction"),
    "stride": ("a run at a month-end stride — standing on each month's "
               "last row of the curve, the forecast is the forward "
               "window from that date; it stays empty until one month "
               "of rows has passed"),
}

_MARGIN_PROMISE: dict[str, str] = {
    "high": (
        "the HIGH side (a heavy margin balance — top decile of own "
        "history, the leveraged reading) — leveraged longs are crowded "
        "and fragile under forced unwinds: the forward LOW of the "
        "curve and the underlying price measures the deleveraging "
        "drawdown risk this side carries, the forward HIGH the "
        "remaining stretch of the crowded run"),
    "low": (
        "the LOW side (a drained margin balance — bottom decile of own "
        "history, the deleveraged reading) — cash-market leverage has "
        "cleared out: the forward HIGH of the curve and the underlying "
        "price measures the re-leveraging / recovery room, the forward "
        "LOW the remaining tail while leverage stays drained"),
}

_UNDERLYING_CLAUSE = (
    "the second target, the security's own movement curve, no "
    "benchmark: the raw close level (index; the industry composite "
    "mean_close) or the chain of the source-published daily changes "
    "(etf / stock — split- and dividend-robust) — answering the core "
    "risk question: when leverage sits in its high or low zone, how "
    "high and how low does the underlying price go over the "
    "next horizons (a % change vs the date)")

_MARGIN_STUDY_NOTE = (
    "No pooled cross-sectional separation study has been frozen for "
    "the margin risk rule yet — the dated month-end forecast runs in "
    "analysis_signals.risk_performance are the live measured record on "
    "each security's own history (extending as margin history grows).")

# --- the roof_floor_gap type (2026-12-12) -----------------------------------
# Imported from the MA-Spread page's Roof/Floor Gaps read: that section
# draws, per chosen window, the two GAP lines — Gap Low(Wd) = close − the
# window's rolling MINIMUM valid close (>= 0, the distance off the floor)
# and Gap High(Wd) = close − the window's rolling MAXIMUM valid close
# (<= 0, the distance off the roof) — over the code's own rows INCLUDING
# today. The source is analysis.mov_ave_spreads_roof_and_floor_lines at
# EACH RULE'S OWN period (the table stores no whole-window extremes; the
# steps compute the rolling min/max off the fetched closes exactly like
# the read-time gap CTE — a ROWS frame of the last window's rows
# including today, clamped at the series head). EIGHT sub types, one row
# per (code, date, sub type) each, ONE PER DAY RANGE in both families
# (config.POSITION_RULES / config.SLOPE_RULES, codes ascending by window
# and mapping 1:1):
#   range_position_60d / _120d / _252d / _504d (2026-12-13,
#       user-directed "for Roof/Floor Gaps · range position, also split
#       to 60d, 120d, 252d and 504d to map Roof/Floor Gaps · slope" —
#       the single-window `range_position` = code 1 retired with the
#       split) — the two gap lines folded into ONE bounded monotone
#       gauge: the floor gap as a share of the whole range, in PERCENT —
#       gap_low / (gap_low − gap_high) × 100 = (close − min) /
#       (max − min) × 100. 0 = the close sits on the window floor,
#       100 = it presses the window roof; the own-history rank splits
#       the sides exactly (HIGH = roof-pressed, LOW = floor-tested).
#   slope_60d / _120d / _252d / _504d (2026-12-12, user-directed "under
#       the Roof/Floor Gaps implement another sub type for slope, keep
#       the current range position", then "the since extreme should have
#       multiple days, e.g., 60d, 120d, 252d, 2y, etc, should build as
#       in diff sub type rules per day range") — the SIGNED SLOPE gauge,
#       the pace off the ACTIVE extreme in PERCENT PER SESSION: in the
#       upper half of the range (position >= 50) the reading is the
#       climb off the floor, +(close − min) / min × 100 / the sessions
#       since the window min last held; in the lower half the fall off
#       the roof, negated, −(max − close) / max × 100 / the sessions
#       since the window max last held. Positive = climbing, negative =
#       falling, magnitude = steepness, 0 = sitting at the extreme; the
#       own-history rank's HIGH decile is the steepest-climb (stretched)
#       population and its LOW decile the steepest-fall (broken) one.


class RiskReadingSpec(BaseModel):
    """How the curve's two ends read — the SIDES are the generic
    positional pair HIGH / LOW (the outer zones of the own-history
    rank, user-directed 2026-12-11 "the side is only named high/low");
    ``leveraged_end`` states which end carries the rule's RISK reading —
    never inverted: for the margin balance the HIGH end is the leveraged
    side (elevated leveraged longs, fragile under forced unwinds), the
    LOW end the deleveraged one. A side is a READING, never a trigger.
    ``side_words`` — the rule's OWN word for each end when the
    leveraged/deleveraged pair does not apply (the roof/floor gap
    rules: roof-pressed / floor-tested; the slope: steep climb /
    steep fall); the page renders it beside the side chips instead of
    the default pair."""

    leveraged_end: Literal["low", "high"]
    note: str
    side_words: dict[str, str] | None = None


class RiskRule(BaseModel):
    """One risk rule document (JSON) — a (risk_type, risk_sub_type) pair
    with its curve, its reading and its evaluation.

    ``window_days`` — the rule's SOURCE window in trading days (the
    ma-spread roof/floor lines period the curve folds; the API's
    frontier read passes it as the source_window arg). NULL for rules
    without a windowed range source (the margin balance)."""

    risk_type: str
    risk_sub_type: str
    # the one-sentence knowledge line (the rules panel's meaning)
    meaning: str
    curve: CurveSpec
    reading: RiskReadingSpec
    evaluation: EvaluationSpec
    note: str
    window_days: int | None = None

    def side_zone(self, side: str) -> tuple[float, float]:
        """The [lo, hi] band of the own-history rank (0..1) a date's
        trailing rank must sit in for ``side`` to be IN FORCE there —
        the sides are the generic positional pair (high / low,
        user-directed 2026-12-11): the outer ``zone_frac`` of the rank
        at the side's own end (high = the top band, low = the bottom
        one); the document's ``reading.leveraged_end`` only says which
        end carries the rule's risk reading."""
        z = self.evaluation.zone_frac
        return (1.0 - z, 1.0) if side == "high" else (0.0, z)

    def horizon_code(self, horizon_label: str) -> int:
        """A horizon label's static.label_dim 'risk_horizon' code."""
        return RISK_HORIZON_CODE[horizon_label]

    @property
    def sub_type_label(self) -> str:
        """The rule's sub-type label — the duck-typed contract read by
        the shared ForwardExtremesStep across rule families."""
        return self.risk_sub_type


def _margin_evaluation() -> EvaluationSpec:
    return EvaluationSpec(
        benchmark=None,
        change_unit="pct",
        underlying=UnderlyingSpec(
            change_unit="pct",
            note=_UNDERLYING_CLAUSE,
        ),
        expectation={
            **_EXPECTATION_COMMON,
            "high": _MARGIN_PROMISE["high"],
            "low": _MARGIN_PROMISE["low"],
            "underlying": _UNDERLYING_CLAUSE,
        },
        measures=list(MEASURES),
        note=_MARGIN_STUDY_NOTE,
    )


def _margin_rule(sec_type: str) -> RiskRule:
    """The margin balance rule document of ONE scope (2026-12-12,
    user-directed "for analysis signals risk margin, only industry and
    exchange are included, remove other scopes", then "for industry,
    let use stock margin, not etf"): the curve, reading and evaluation
    are the family's; the meaning and the curve label name the scope's
    own curve construction (industry: the per-member-NORMALIZED STOCK
    balance — the ETF side stays out; exchange: the venue's OFFICIAL
    market-wide total off analysis.exchange_margin_summary — no
    membership, so the EMA6 walk excludes null-curve dates only)."""
    if sec_type == "exchange":
        meaning = (
            "The exchange's market-wide margin financing balance "
            "(融资余额): HIGH = crowded leverage fragile under forced "
            "unwinds, LOW = cleared-out positioning."
        )
        curve_label = "Margin balance (EMA6)"
    else:
        meaning = (
            "The industry's stock margin financing balance (融资余额): "
            "HIGH = crowded leverage fragile under forced unwinds, "
            "LOW = cleared-out positioning."
        )
        curve_label = "Stock margin balance (EMA6)"
    return RiskRule(
        risk_type="margin",
        risk_sub_type="balance",
        meaning=meaning,
        curve=CurveSpec(
            source="value", unit="yuan", axis="left",
            label=curve_label,
        ),
        reading=RiskReadingSpec(
            leveraged_end="high",
            note=(
                "A HIGH margin balance (top decile of own history) is "
                "the LEVERAGED side — crowded leveraged longs carrying "
                "forced-unwind risk; a LOW balance (bottom decile) is "
                "the DELEVERAGED side."
            ),
        ),
        evaluation=_margin_evaluation(),
        note=_NO_PARAMS_NOTE,
    )


def _gap_evaluation() -> EvaluationSpec:
    return EvaluationSpec(
        benchmark=None,
        # the curve target is the range position in PERCENT (0..100) —
        # its forward extremes read as percentage-point moves of the
        # position (a ratio % change would explode off a near-floor
        # base); the underlying target stays a % price move
        change_unit="pp",
        underlying=UnderlyingSpec(
            change_unit="pct",
            note=_UNDERLYING_CLAUSE,
        ),
        expectation={
            **_EXPECTATION_COMMON,
            "high": _GAP_PROMISE["high"],
            "low": _GAP_PROMISE["low"],
            "benchmark": (
                "no benchmark on either target: the curve target is the "
                "security's own roof/floor range position, the "
                "UNDERLYING target its own price movement curve with no "
                "benchmark"),
            "underlying": _UNDERLYING_CLAUSE,
        },
        measures=list(MEASURES),
        note=_GAP_STUDY_NOTE,
    )


_GAP_PROMISE: dict[str, str] = {
    "high": (
        "the HIGH side (the close presses its window roof — top decile "
        "of own history, the stretched reading): the forward LOW of the "
        "position and the underlying price measures the mean-reversion "
        "pull off the roof this side carries, the forward HIGH the "
        "remaining ride while the close keeps pinning the roof"),
    "low": (
        "the LOW side (the close sits on its window floor — bottom "
        "decile of own history, the washed-out reading): the forward "
        "HIGH of the position and the underlying price measures the "
        "recovery room off the floor, the forward LOW the remaining "
        "breakdown tail while the close stays pinned there"),
}

_GAP_STUDY_NOTE = (
    "No pooled cross-sectional separation study has been frozen for "
    "the roof/floor gap risk rule yet — the dated month-end forecast "
    "runs in analysis_signals.risk_performance are the live measured "
    "record on each security's own history (extending as the ma-spread "
    "roof/floor lines grow).")

def _position_rule(sub_label: str, window: int) -> RiskRule:
    """The range-position rule document of ONE day range (the label +
    window ride config.POSITION_RULES; the sub type's label code lives
    in the mirror)."""
    word = _window_word(window)
    return RiskRule(
        risk_type="roof_floor_gap",
        risk_sub_type=sub_label,
        meaning=(
            f"Where the close sits inside its {word} roof/floor close "
            "range, 0 = on the floor / 100 = pressing the roof: HIGH "
            "= roof-pressed (reversal-prone), LOW = floor-tested."
        ),
        curve=CurveSpec(
            source="value", unit="percent", axis="left",
            label=f"Range position ({window}d)",
        ),
        reading=RiskReadingSpec(
            leveraged_end="high",
            side_words={"high": "roof-pressed", "low": "floor-tested"},
            note=(
                "A HIGH range position (top decile of own history) is "
                "the ROOF-PRESSED side — the close pinning its window "
                "roof, the stretched end a mean reversion pulls off; a "
                "LOW position (bottom decile) is the FLOOR-TESTED "
                "side — the close sitting on its window floor, the "
                "washed-out breakdown-zone end."
            ),
        ),
        evaluation=_gap_evaluation(),
        note=_NO_PARAMS_NOTE,
        window_days=window,
    )


# --- the slope rules, one per day range (2026-12-12) ------------------------
# The family's STEEPNESS reading (user-directed "under the Roof/Floor
# Gaps implement another sub type for slope, keep the current range
# position", then "the since extreme should have multiple days, e.g.,
# 60d, 120d, 252d, 2y, etc, should build as in diff sub type rules per
# day range"): how FAST the security moves off the extreme its
# range-half faces — ONE sub-type rule per day range, each folding the
# ma-spread roof/floor range of its OWN window (config.SLOPE_RULES,
# codes ascending by window). The signed construction keeps both
# directions of the family's original risk reading on ONE curve — a
# steep climb off the floor reads positive, a steep fall off the roof
# reads negative — and the gauge stays continuous, so the generic
# rank-zone sides work unchanged: the HIGH decile = the steepest climbs
# (the stretched, reversal-prone extension population), the LOW decile
# the steepest falls (the broken, continuation-prone one). Shorter
# windows read the fast swing off the recent swing extreme; longer
# windows the leg off the year / two-year anchor.

_SLOPE_PROMISE: dict[str, str] = {
    "high": (
        "the HIGH side (the steepest climbs — top decile of the slope's "
        "own history, the extended reading): the forward LOW of the "
        "slope measures how far the steep climb decays toward calm, "
        "the forward HIGH the next escalation; the UNDERLYING target "
        "answers the risk question directly — how far the price "
        "travels over the horizons from a steeply-extended month end"),
    "low": (
        "the LOW side (the steepest falls — bottom decile, the negated "
        "pace off the roof, the broken reading): the forward HIGH of "
        "the slope measures the fall's decay / rebound, the forward "
        "LOW the next leg down; the underlying target the price path "
        "from a steeply-broken month end"),
}

_SLOPE_STUDY_NOTE = (
    "No pooled cross-sectional separation study has been frozen for "
    "the roof/floor slope risk rules yet — the dated month-end forecast "
    "runs in analysis_signals.risk_performance are the live measured "
    "record on each security's own history (extending as the ma-spread "
    "roof/floor lines grow).")


def _slope_evaluation() -> EvaluationSpec:
    return EvaluationSpec(
        benchmark=None,
        # the curve target is the signed slope in PERCENT PER SESSION —
        # its forward extremes read as percentage-point moves of the
        # pace (a ratio % change is meaningless on a signed, zero-
        # crossing gauge); the underlying target stays a % price move
        change_unit="pp",
        underlying=UnderlyingSpec(
            change_unit="pct",
            note=_UNDERLYING_CLAUSE,
        ),
        expectation={
            **_EXPECTATION_COMMON,
            "high": _SLOPE_PROMISE["high"],
            "low": _SLOPE_PROMISE["low"],
            "benchmark": (
                "no benchmark on either target: the curve target is the "
                "security's own signed slope gauge, the UNDERLYING "
                "target its own price movement curve with no benchmark"),
            "underlying": _UNDERLYING_CLAUSE,
        },
        measures=list(MEASURES),
        note=_SLOPE_STUDY_NOTE,
    )


def _window_word(window: int) -> str:
    """The document wording for a day-range window (shared by the
    position and slope families): '60-session' … with the repo's
    252-rows-a-year year tag on whole-year windows (504 -> '2y')."""
    tag = (f" ({window // 252}y)" if window >= 252 and window % 252 == 0
           else "")
    return f"{window}-session{tag}"


def _slope_rule(sub_label: str, window: int) -> RiskRule:
    """The slope rule document of ONE day range (the label + window ride
    config.SLOPE_RULES; the sub type's label code lives in the mirror)."""
    word = _window_word(window)
    return RiskRule(
        risk_type="roof_floor_gap",
        risk_sub_type=sub_label,
        meaning=(
            f"The close's pace off the active extreme of its {word} "
            "roof/floor range, % per session (positive = climbing, "
            "negative = falling): HIGH = steepest climb, LOW = "
            "steepest fall."
        ),
        curve=CurveSpec(
            source="value", unit="percent", axis="right",
            label=f"Slope since extreme ({window}d)",
        ),
        reading=RiskReadingSpec(
            leveraged_end="high",
            side_words={"high": "steep climb off the low",
                        "low": "steep fall off the high"},
            note=(
                "BOTH ends carry the extension reading — the steepness "
                "of the move off the range-half's extreme: a HIGH "
                "slope rank (top decile) is the STEEP-CLIMB side, "
                "extended off the window floor fast, reversal-prone; "
                "a LOW rank the STEEP-FALL side, dropping off the "
                "window roof fast, continuation-prone. Small paces "
                "between = the calm middle. A side is a reading, never "
                "a trigger."
            ),
        ),
        evaluation=_slope_evaluation(),
        note=_NO_PARAMS_NOTE,
        window_days=window,
    )


# --- the trend type (2026-12-16) --------------------------------------------
# The TREND-STRUCTURE reading (user-directed "study and implement the
# trending in continuous kernel for the top 20% percentile, that getting
# strong monotone as approaching to max"): the current rise/fall leg's
# Kaufman-efficiency monotonicity off analysis.trend_days (the equity
# scopes — the ones the signals tier classifies). ONE sub type
# (leg_monotone). It is the continuous kernel's trending dim's curve —
# the dim registers at weight 0 (the trainer's Stage-C coordinate), per
# the measured record below.

_TREND_PROMISE: dict[str, str] = {
    "high": (
        "the HIGH side (a long, strongly monotone leg — top decile of "
        "the curve's own history, the trend-extended reading): the "
        "forward LOW of the curve measures how far the monotonicity "
        "decays toward the leg's break, the forward HIGH the remaining "
        "extension; the UNDERLYING target answers the risk question "
        "directly — how far the price travels over the horizons from a "
        "trend-extended month end"),
    "low": (
        "the LOW side (a young / choppy leg — bottom decile, the "
        "unextended reading): the forward HIGH of the curve measures "
        "the leg's strengthening room, the forward LOW its fizzling; "
        "the underlying target the price path from a young or choppy "
        "trend"),
}

#: THE MEASURED RECORD (temp_scripts/trend_monotone_dim_study_2026-12-16
#. py, 522 index codes, each code's trailing five years, the user's
#: 80/20 protocol): the curve's TOP-20% zone (rank >= 0.8) marks an
#: ERA-STABLE UNDERLYING TREND CONTINUATION — rise-HIGH beat rise-rest
#: on the realized 20d blend in BOTH eras (+0.51% vs +0.27% train,
#: +0.17% vs −0.05% test) and fall-HIGH fell harder than fall-rest in
#: both (test −1.22% vs −0.27%; train +0.43% vs +0.33%, the train era
#: a rising market) — but the FIRED-EVENT scaler direction FLIPS
#: between eras (buy spread HIGH−rest +0.89pp train → −0.38pp test,
#: the shifted placebo ≈ 0 on train) — the singleton-strategy-tuning
#: skill's Part 34 noise signature. So the curve ships as substrate
#: and the kernel dim (risk.trend.leg_monotone) as a trainer
#: coordinate AT WEIGHT 0 — never a shipped default; a weight the
#: trainer commits is its own per-code OOS-gated decision.
_TREND_STUDY_NOTE = (
    "The pooled separation study is frozen "
    "(temp_scripts/trend_monotone_dim_study_2026-12-16.py + .out.txt): "
    "the top-20% zone's underlying trend continuation is era-stable "
    "while the fired-event scaler direction is era-unstable (the "
    "kernel's Part 34 noise signature) — the curve is substrate and the "
    "kernel dim a weight-0 trainer coordinate. The dated month-end "
    "forecast runs in analysis_signals.risk_performance are the live "
    "measured record on each security's own history.")


def _trend_evaluation() -> EvaluationSpec:
    return EvaluationSpec(
        benchmark=None,
        # the curve target is the monotonicity RATIO (0..1) — its
        # forward extremes read as ratio-point (pp) moves (a % change
        # would explode off a near-zero base); the underlying target
        # stays a % price move
        change_unit="pp",
        underlying=UnderlyingSpec(
            change_unit="pct",
            note=_UNDERLYING_CLAUSE,
        ),
        expectation={
            **_EXPECTATION_COMMON,
            "high": _TREND_PROMISE["high"],
            "low": _TREND_PROMISE["low"],
            "benchmark": (
                "no benchmark on either target: the curve target is the "
                "security's own monotonicity gauge, the UNDERLYING "
                "target its own price movement curve with no benchmark"),
            "underlying": _UNDERLYING_CLAUSE,
        },
        measures=list(MEASURES),
        note=_TREND_STUDY_NOTE,
    )


_TREND_RULE = RiskRule(
    risk_type="trend",
    risk_sub_type="leg_monotone",
    meaning=(
        "How monotonic the security's current rise/fall trend leg is "
        "(Kaufman efficiency 0..1, from the leg's 3rd day), own-history "
        "rank: HIGH = a long, strongly monotone (trend-extended) leg."
    ),
    curve=CurveSpec(
        source="value", unit="ratio", axis="right",
        label="Trend leg monotone",
    ),
    reading=RiskReadingSpec(
        leveraged_end="high",
        side_words={"high": "trend-extended", "low": "young / choppy"},
        note=(
            "The curve reads only on days inside a rise/fall leg "
            "(analysis.trend_days' directional states; a leg carries "
            "its first reading on its 3rd day — a 1-2-day leg is "
            "trivially perfect). A HIGH rank (top decile) is the "
            "TREND-EXTENDED side — the leg has run long AND clean, the "
            "monotone-into-max reading; a LOW rank a YOUNG or CHOPPY "
            "leg. A side is a reading, never a trigger."
        ),
    ),
    evaluation=_trend_evaluation(),
    note=_NO_PARAMS_NOTE,
)


# The registry — one rule per (risk_type, risk_sub_type); the rules a
# type carries, in sub-type order (the page's rules table order): the
# position day ranges 60..504 first, then the slope day ranges 60..504
# — the two families mapping 1:1 per window. The margin document here
# is the INDUSTRY scope's wording — the canonical document the
# evaluation and the steps read; the rules STEP writes the scope's own
# wording per sec_type (_rule_for_scope).
_RULES: dict[tuple[str, str], RiskRule] = {
    ("margin", "balance"): _margin_rule("industry"),
    **{("roof_floor_gap", label): _position_rule(label, window)
       for label, window in config.POSITION_RULES},
    **{("roof_floor_gap", label): _slope_rule(label, window)
       for label, window in config.SLOPE_RULES},
    ("trend", "leg_monotone"): _TREND_RULE,
}

# The risk types each sec_type carries rules for (2026-12-12,
# user-directed "in analysis signals Margin risk curves, only show
# industry normalized", then — the same day — "for analysis signals
# risk margin, only industry and exchange are included, remove other
# scopes"): the margin type rides the INDUSTRY scope's per-member-
# NORMALIZED curve AND the EXCHANGE scope's official market-wide
# totals (codes 'SS' / 'SZ' off analysis.exchange_margin_summary —
# the venue has no membership, so no member-change exclusion) — and
# NO other scope. The roof_floor_gap family (the ma-spread roof/floor
# lines cover its universes) rides the equity scopes AND the industry
# scope, whose margin curves stay: industry carries BOTH types,
# exchange MARGIN ONLY. The trend type (2026-12-16) rides the EQUITY
# scopes only — the scopes analysis.trend_days classifies (the
# signals tier's important-codes stock scope stamps exactly those
# rows).
_TYPES_BY_SEC_TYPE: dict[str, tuple[str, ...]] = {
    "etf": ("roof_floor_gap", "trend"),
    "index": ("roof_floor_gap", "trend"),
    "stock": ("roof_floor_gap", "trend"),
    "industry": ("margin", "roof_floor_gap"),
    "exchange": ("margin",),
}


def _rule_for_scope(sec_type: str, rule: RiskRule) -> RiskRule:
    """The rule document ONE sec_type's general row carries — the
    registry document verbatim except the margin rule, whose curve
    construction wording follows the scope's source (the curve spec,
    reading and evaluation are identical across the margin scopes)."""
    if rule.risk_type == "margin":
        return _margin_rule(sec_type)
    return rule


def rule_of(risk_type: str, risk_sub_type: str) -> RiskRule:
    """The GENERAL rule document of a (risk_type, risk_sub_type) pair —
    the single source of the rule's curve, side zones and forecast
    evaluation."""
    return _RULES[(risk_type, risk_sub_type)]


def rules_of(risk_type: str) -> list[RiskRule]:
    """The rules a risk type carries, in registry order."""
    return [rule for (t, _s), rule in _RULES.items() if t == risk_type]


def _row(sec_type: str, rule: RiskRule) -> dict:
    """One GENERAL row's payload (the write boundary): the label codes,
    the rule's class name, the document and its (empty) params."""
    return {
        "sec_type": SEC_TYPE_CODE[sec_type],
        "code": GENERAL_CODE,
        "risk_type": RISK_TYPE_CODE[rule.risk_type],
        "risk_sub_type": RISK_SUB_TYPE_CODE[rule.risk_sub_type],
        "rule_entry": type(rule).__name__,
        "rules": rule.model_dump(mode="json"),
        "params": NO_PARAMS,
    }


class RisksRules:
    """The general rule rows the pipeline writes — one per (sec_type,
    risk_type, risk_sub_type)."""

    @staticmethod
    def rows() -> list[dict]:
        out: list[dict] = []
        for st, types in _TYPES_BY_SEC_TYPE.items():
            for t in types:
                for rule in rules_of(t):
                    out.append(_row(st, _rule_for_scope(st, rule)))
        return out

    @staticmethod
    def types_of(sec_type: str) -> tuple[str, ...]:
        """The risk types a sec_type carries rules for."""
        return _TYPES_BY_SEC_TYPE[sec_type]


class RisksRulesStep:
    """Writes the GENERAL rule rows of analysis_signals.risk_rules (the
    risks pipeline's rule step): an idempotent per-row upsert through
    the sql_writes action file, then a RECONCILE PURGE — the general
    rows of (sec_type, risk_type, risk_sub_type) combos the registry no
    longer carries are deleted (the rules registry is this module's
    _RULES map, so a dropped type must not linger as a current-state
    rule — and neither must a dropped SUB type of a kept type).
    ``conn`` is the run's write connection."""

    _ACTION = "analysis/analysis_signals/risks/rules/risk_rules/upsert_general"
    _PURGE_ACTION = (
        "analysis/analysis_signals/risks/rules/risk_rules/"
        "purge_uncarried_general")
    _PURGE_SUBS_ACTION = (
        "analysis/analysis_signals/risks/rules/risk_rules/"
        "purge_uncarried_subs")

    def __init__(self, conn) -> None:
        self._conn = conn

    async def write(self) -> int:
        """Returns the number of general rule rows written."""
        rows = RisksRules.rows()
        for row in rows:
            write = render_sql_write(
                self._ACTION,
                row["sec_type"], row["code"],
                row["risk_type"], row["risk_sub_type"],
                row["rule_entry"],
                json.dumps(row["rules"], ensure_ascii=False),
                json.dumps(row["params"], ensure_ascii=False),
            )
            await self._conn.execute(write.sql, *write.params)
        n_purged = await self._purge_uncarried()
        logger.info("[risks:rules] %d general rule rows -> %s "
                    "(no params as a start)%s", len(rows), RULES_TABLE,
                    f"; {n_purged} uncarried general row(s) purged"
                    if n_purged else "")
        return len(rows)

    async def _purge_uncarried(self) -> int:
        """Deletes the GENERAL rule rows the registry no longer
        carries, at BOTH grains: the (sec_type, risk_type) combos no
        type rule covers (the 2026-12-12 equity scopes left the margin
        type for the roof_floor_gap one) and, within a carried type,
        the sub types no rule covers (the roof_floor_gap_risk type's
        2026-12-12 same-day revert)."""
        n = 0
        for st, types in _TYPES_BY_SEC_TYPE.items():
            sec_code = SEC_TYPE_CODE[st]
            keep_types = sorted(RISK_TYPE_CODE[t] for t in types)
            write = render_sql_write(self._PURGE_ACTION,
                                     sec_code, keep_types)
            result = await self._conn.execute(write.sql, *write.params)
            n += _deleted_row_count(result)
            # within each carried type, drop the subs no rule covers
            for t in types:
                keep_subs = sorted(
                    RISK_SUB_TYPE_CODE[r.risk_sub_type]
                    for r in rules_of(t))
                write = render_sql_write(self._PURGE_SUBS_ACTION,
                                         sec_code,
                                         RISK_TYPE_CODE[t], keep_subs)
                result = await self._conn.execute(write.sql, *write.params)
                n += _deleted_row_count(result)
        return n
