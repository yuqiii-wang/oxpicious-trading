"""The trend-regime RULES (analysis.analysis_signals.trend_regimes.rules) —
the rule layer of the Trends & Regimes page, modelled on the Valuation
page's rules (analysis.analysis_signals.valuation.rules: rule_entry + a
JSON document + params; the risks tier's reconcile purge).

The page DESCRIBES THE DAY SIGNAL META (2026-12-14, user-directed "in
analysis signal add a new card metadata, which is to describe the day
signal meta"; the tier renamed to Trends & Regimes 2026-12-16): the
per-(security, day) CONTEXT states the signal rules split on or read
beside their trigger. A trend-regime RULE is a (trend_regime_type,
trend_regime_sub_type) pair — the page's TYPE pick selects the family,
the SUB TYPES under it are its rules — and EVERY RULE HAS AN
UNDERLYING: the document's ``underlying`` names the EXISTING store the
rule displays (the table, the state column, the static.label_dim domain
its SMALLINT code decodes through, the companion evidence columns).

THE DATA IS IMPORTED, NEVER RECOMPUTED (user-directed "both have existing
data in DB, import them as the underlying to display, no duplicate
computation"): this tier owns NO substrate table of its own — the page
reads the owning pipelines' tables through the API's sql views, and the
only thing written is the rule DOCUMENT.

A STATE IS A DAY CONTEXT, NEVER A TRIGGER: the trend-regime rules fire
nothing — the signal tier's rule cells split on the (trend, regime) pair
(the same sub signal measures different bars per state), and the Custom
tier's no-action rules read the day's trend as their context chip.

The page carries NO PARAMETER INPUT: a trend-regime rule adapts no
parameter — the general row's params is {} (the valuation rules' "no
params as a start").

Class-first: every document is a pydantic model (validated at build,
serialized with model_dump at the write boundary — never a loose dict
riding the compute)."""
from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, Field

from _common.labels import (
    MA_ALIGNMENT_CODE,
    REGIME_CODE,
    SEC_TYPE_CODE,
    TREND_CODE,
    TREND_REGIME_SUB_TYPE_CODE,
    TREND_REGIME_TYPE_CODE,
)
from _common.log_setup import setup_logging
from _common.sql_writes import render_sql_write
from builds.market_regimes.config import AMT_BAR, VOL_BAR

logger = setup_logging("trend_regimes")

RULES_TABLE = "analysis_signals.trend_regimes_rules"

# The general rule's code key (never a real security code — '*' cannot be
# an index / ETF / stock / industry id; the valuation rules' convention).
GENERAL_CODE = "*"

# The rules ship with NO params (see the module docstring).
NO_PARAMS: dict[str, object] = {}

_NO_PARAMS_NOTE = (
    "No parameter: the rule's params are empty — a trend-regime rule "
    "adapts none (it displays a stored day state); the page carries no "
    "parameter input."
)

# --- the evidence the page states per rule (the rule document's definition)
# What the rules panel's Evidence cell + the expansion state off the
# underlying's stored rows — nothing measured here.
MEASURES = [
    "latest_state", "run_days", "share_of_days",
    "run_duration_audit", "run_top20",
]

# The expectation's shared clauses — how a trend-regime rule is READ.
_EXPECTATION_COMMON: dict[str, str] = {
    "latest_state": ("the state on the underlying's newest day — the day "
                     "context in force"),
    "run_days": ("how many underlying rows that state has held — the "
                 "length of the current same-state run"),
    "share_of_days": ("each state's share of the underlying's rows on "
                      "record for the security"),
    "run_duration_audit": ("each state's run-length audit over the "
                           "trailing five years of its own rows (the 5y "
                           "lookback cap): the completed same-state runs' "
                           "count, mean, sample std, median and top-20% "
                           "cutoff — how long the state typically holds "
                           "before it ends; folded at read time off the "
                           "same stored rows, the live run never in its "
                           "own reference"),
    "run_top20": ("the current run's length percentile vs its state's "
                  "completed runs, flagged when it sits in the top 20% "
                  "— a run as long as the longest fifth of its history, "
                  "past the typical end"),
    "state_runs": ("the history below the chart: every contiguous "
                   "same-state run, newest first — its start, end and "
                   "days, each with its duration percentile / z / "
                   "top-20% flag"),
    "why": ("a state is a day CONTEXT, never a trigger: the signal rules' "
            "cells split on (trend x regime), so the same sub signal "
            "measures different bars per state — the trend-regime rules "
            "fire nothing of their own"),
    "imported": ("imported, never recomputed: the page reads the owning "
                 "pipeline's stored rows through the API's sql views — "
                 "this tier computes nothing"),
}

# The day states each rule's column takes (the static.label_dim domain's
# DAY-STATE labels; the 'all' codes of 'trend' / 'regime' are the rules
# tier's POOLED stamp, never a day state, and stay out).
_TREND_STATES: tuple[str, ...] = ("top", "bottom", "rise", "fall", "unknown")
_REGIME_STATES: tuple[str, ...] = ("calm", "hot", "panic", "quiet")
_ALIGNMENT_STATES: tuple[str, ...] = ("bearish", "mixed", "bullish")


class EvidenceColumn(BaseModel):
    """One companion column of the underlying shown beside the state — the
    evidence the state was classified from (the regime's z-scores, the
    alignment's score)."""

    column: str
    label: str
    unit: str
    note: str


class UnderlyingSpec(BaseModel):
    """THE UNDERLYING of a rule — the EXISTING store the page displays for
    it, imported verbatim. ``table`` / ``column`` name the state store
    (the API's sql views read it — never recomputed here); ``label_domain``
    is the static.label_dim domain the column's SMALLINT code decodes
    through; ``owner`` the pipeline that writes the store; ``evidence`` the
    companion columns the page shows beside the state; ``label`` the chart
    series name."""

    table: str
    column: str
    label_domain: str
    owner: str
    label: str
    evidence: list[EvidenceColumn] = Field(default_factory=list)
    note: str


class StateSpec(BaseModel):
    """One day STATE of the underlying's column: its static.label_dim code,
    its label word and what the state means."""

    code: int
    label: str
    meaning: str


class ReadingSpec(BaseModel):
    """How the day reads — the STATES the underlying's column takes, each
    with its meaning. A state is a day CONTEXT, never a trigger.
    ``null_state`` says what a missing / NULL state reads as."""

    states: list[StateSpec] = Field(min_length=1)
    null_state: str
    note: str


class EvaluationSpec(BaseModel):
    """How the rule is READ on the page — the stored states themselves
    (``kind`` imported_states, ``recomputed`` False by construction): the
    latest day's state, its run, each state's share of the days, the
    history as contiguous same-state runs, and each state's run-DURATION
    audit (mean / std / +-2sigma / top-20% cutoff off the trailing-5y
    completed runs, folded at read time by the API service — never a
    pipeline computation, never a stored column). Unlike the valuation /
    risks evaluation there is no forecast and no measured performance —
    nothing is computed on this tier."""

    kind: Literal["imported_states"] = "imported_states"
    recomputed: Literal[False] = False
    stride: Literal["day"] = "day"
    measures: list[str]
    history: Literal["state_runs"] = "state_runs"
    expectation: dict[str, str]
    note: str


class TrendRegimeRule(BaseModel):
    """One trend-regime rule document (JSON) — a (trend_regime_type,
    trend_regime_sub_type) pair with its underlying, its day states and
    how the rule is read."""

    trend_regime_type: str
    trend_regime_sub_type: str
    # the one-sentence knowledge line (the rules panel's meaning)
    meaning: str
    underlying: UnderlyingSpec
    reading: ReadingSpec
    evaluation: EvaluationSpec
    note: str

    @property
    def sub_type_label(self) -> str:
        """The rule's sub-type label."""
        return self.trend_regime_sub_type


def _states(domain_codes: dict[str, int], order: tuple[str, ...],
            meanings: dict[str, str]) -> list[StateSpec]:
    """The rule's day states in the given order, their codes read off the
    static.label_dim Python mirror (never a copied literal — the domain's
    code order is the single source)."""
    return [
        StateSpec(code=domain_codes[label], label=label,
                  meaning=meanings[label])
        for label in order
    ]


def _evaluation(note: str) -> EvaluationSpec:
    """How a trend-regime rule is read: the stored day states — nothing
    computed, no forecast."""
    return EvaluationSpec(
        measures=list(MEASURES),
        expectation=dict(_EXPECTATION_COMMON),
        note=note,
    )


_TREND_MEANINGS: dict[str, str] = {
    "top": ("stationed at an overextended HIGH: the price-vs-MA252 gap "
            "sits beyond its own trailing 252-row 90th percentile with a "
            "rising MA20 slope, and the leg is NOT traveling (under the "
            "travel bar, or the efficiency guard disagrees) — the "
            "small-fluctuation state parked at the band's top edge; it "
            "yields to a live opposite episode"),
    "bottom": ("stationed at an overextended LOW: the price-vs-MA252 gap "
               "beyond its own trailing 252-row 10th percentile with a "
               "falling MA20 slope, the leg NOT traveling — the mirror of "
               "top; it yields to a live opposite episode"),
    "rise": ("an up move in progress: a Wilder-RSI(10) re-entry episode "
             "above the fixed 50 + 12.5 momentum zone alive (through up to "
             "5 out-of-band traded rows, the 10-row Kaufman efficiency "
             "guard agreeing — including the 40-row deep-anchor turn "
             "window after a deep RSI touch), OR a traveling up-extreme: "
             "the leg has moved 4+ close-volatility units off the prior "
             "60-row low with the guard agreeing"),
    "fall": ("a down move in progress — the mirror of rise: the Wilder-"
             "RSI(10) re-entry episode below the fixed 50 - 12.5 zone, or "
             "a traveling down-extreme (4+ close-volatility units off the "
             "prior 60-row high)"),
    "unknown": ("neither episode alive — RSI mid-band, dissolved momentum, "
                "or the warm-up head of the history"),
}

_REGIME_MEANINGS: dict[str, str] = {
    "calm": (f"vol_z <= vol_bar and amt_z <= amt_bar — nothing elevated "
             f"(the build's bars: vol_bar {VOL_BAR:g}, amt_bar {AMT_BAR:g}; "
             "every row records the bars it was classified under). Also "
             "the label of the no-state days — a code's first 60 rows — "
             "which carry NULL evidence"),
    "hot": ("vol_z > vol_bar AND amt_z > amt_bar — elevated volatility "
            "WITH volume expansion (the retired 'hyped' episode)"),
    "panic": ("vol_z > vol_bar AND amt_z <= amt_bar — elevated volatility "
              "WITHOUT volume expansion (exhaustion / unwind)"),
    "quiet": ("vol_z <= vol_bar AND amt_z > amt_bar — volume expansion "
              "without price movement (accumulation / distribution)"),
}

_ALIGNMENT_MEANINGS: dict[str, str] = {
    "bearish": ("all five legs negative — the fully inverted chain "
                "close < ma5 < ma20 < ma60 < ma120 < ma252 (空头排列; "
                "score 0)"),
    "mixed": ("the chain is tangled (纠缠) — some legs up, some down "
              "(score 1..4)"),
    "bullish": ("all five legs positive — close > ma5 > ma20 > ma60 > "
                "ma120 > ma252 (多头排列; score 5)"),
}


# -- the rule registry: the GENERAL document of every (trend_regime_type,
# trend_regime_sub_type) the page carries. Single source — the rules step
# writes exactly these rows and purges anything else.

_TREND_RULE = TrendRegimeRule(
    trend_regime_type="trend_regimes",
    trend_regime_sub_type="trend",
    meaning=("The security's daily price-trend state (analysis.trend_days): "
             "rising, falling, topped or bottomed — the first axis of the "
             "(trend, regime) day context the signal rule cells split on."),
    underlying=UnderlyingSpec(
        table="analysis.trend_days",
        column="trend",
        label_domain="trend",
        owner="analysis.analysis_signals",
        label="Trend",
        note=("One row per (code, date) carrying the state alone — the "
              "classification analysis.trends.trend_state.attach_trend "
              "stamps on the signals tier's prepared frame; trailing "
              "quantiles shifted one row, no look-ahead."),
    ),
    reading=ReadingSpec(
        states=_states(TREND_CODE, _TREND_STATES, _TREND_MEANINGS),
        null_state=("no row: the security has no trend classification "
                    "that day — outside the signals tier's scope (a "
                    "stock beyond the important codes) or before its "
                    "first classified row"),
        note=("The 'all' code (4) is the rules tier's POOLED stamp on "
              "sparse families' rule rows — never a day state."),
    ),
    evaluation=_evaluation(
        "The state is the stored classification, read as is — the "
        "trend-spans shading of the Short-Term Movs chart and the live "
        "tier's day-context cell match read the same store."),
    note=_NO_PARAMS_NOTE,
)
_REGIME_RULE = TrendRegimeRule(
    trend_regime_type="trend_regimes",
    trend_regime_sub_type="regime",
    meaning=("The security's daily market regime (stats.market_regimes): "
             "calm, hot, panic or quiet against the code's own trailing "
             "volatility and volume — the second axis of the (trend, "
             "regime) day context."),
    underlying=UnderlyingSpec(
        table="stats.market_regimes",
        column="regime",
        label_domain="regime",
        owner="builds.market_regimes",
        label="Regime",
        evidence=[
            EvidenceColumn(
                column="vol_z", label="Vol z", unit="z",
                note=("the day's EWMA realized return-volatility (span "
                      "20) z-scored against its own trailing 252-row "
                      "moments, SHIFTED one row — NULL on the "
                      "no-state days")),
            EvidenceColumn(
                column="amt_z", label="Amt z", unit="z",
                note=("log(trading_amount) z-scored against the code's "
                      "own trailing 252-row moments, SHIFTED one row — "
                      "NULL on the no-state days")),
        ],
        note=("One row per (code, date) with a positive trading_amount; "
              "the parameter columns record the build's calibration."),
    ),
    reading=ReadingSpec(
        states=_states(REGIME_CODE, _REGIME_STATES, _REGIME_MEANINGS),
        null_state=("no row: the code has no trading_amount that day, "
                    "or the registry does not cover it"),
        note=("The 'all' code (4) is the rules tier's POOLED stamp — "
              "never a day state."),
    ),
    evaluation=_evaluation(
        "The regime is the stored classification under the build's "
        "recorded bars; the z-scores ride beside it as evidence, read "
        "as stored."),
    note=_NO_PARAMS_NOTE,
)
_ALIGNMENT_RULE = TrendRegimeRule(
    trend_regime_type="ma_chain_alignment",
    trend_regime_sub_type="alignment",
    meaning=("The five-leg MA-chain alignment (analysis.mov_ave_spreads_detail): "
             "fully ordered bullish (多头排列), fully inverted bearish "
             "(空头排列) or tangled (纠缠) — the day's trend-structure "
             "context."),
    underlying=UnderlyingSpec(
        table="analysis.mov_ave_spreads_detail",
        column="alignment_state",
        label_domain="ma_alignment",
        owner="analysis.mov_ave_spread",
        label="Alignment",
        evidence=[
            EvidenceColumn(
                column="alignment_score", label="Score", unit="legs",
                note=("count of positive legs among price_vs_ma5, "
                      "ma5_vs_ma20, ma20_vs_ma60, ma60_vs_ma120, "
                      "ma120_vs_ma252 (0..5); NULL with a NULL state")),
        ],
        note=("One row per (code, date) of the MA-spread core table; "
              "NULL state where any leg is NULL (ma252 needs 252 rows) "
              "— insufficient history, never a verdict."),
    ),
    reading=ReadingSpec(
        states=_states(MA_ALIGNMENT_CODE, _ALIGNMENT_STATES,
                       _ALIGNMENT_MEANINGS),
        null_state=("NULL on a stored row: insufficient MA history "
                    "(ma252 needs 252 rows) — never a verdict; no row: "
                    "the MA-spread pipeline has not built the security"),
        note=("Score 5 = bullish, 0 = bearish, 1..4 = mixed — the "
              "verdict is a pure function of the stored score."),
    ),
    evaluation=_evaluation(
        "The verdict and its score are stored columns, read as is — "
        "the MA-Spread page's Alignment chart draws the same score."),
    note=_NO_PARAMS_NOTE,
)


_RULES: dict[tuple[str, str], TrendRegimeRule] = {
    ("trend_regimes", "trend"): _TREND_RULE,
    ("trend_regimes", "regime"): _REGIME_RULE,
    ("ma_chain_alignment", "alignment"): _ALIGNMENT_RULE,
}

# The trend-regime types each sec_type carries a rule for.
_TYPES_BY_SEC_TYPE: dict[str, tuple[str, ...]] = {
    "index": ("trend_regimes", "ma_chain_alignment"),
    "etf": ("trend_regimes", "ma_chain_alignment"),
    "stock": ("trend_regimes", "ma_chain_alignment"),
    "industry": ("trend_regimes", "ma_chain_alignment"),
}

# The sub types under each trend-regime type.
_SUBS_BY_TYPE: dict[str, tuple[str, ...]] = {
    "trend_regimes": ("trend", "regime"),
    "ma_chain_alignment": ("alignment",),
}

# The sub types a (type, scope) does NOT carry — its underlying holds no
# rows there (analysis.trend_days has no industry rows, so the industry
# scope's trend_regimes type is the regime rule alone).
_ABSENT_SUBS: dict[tuple[str, str], tuple[str, ...]] = {
    ("trend_regimes", "industry"): ("trend",),
}


def subs_of(trend_regime_type: str, sec_type: str) -> tuple[str, ...]:
    """The trend-regime sub types (rules) a scope carries under a
    trend-regime type — the registry's sub types minus the ones whose
    underlying holds no rows in that scope."""
    absent = _ABSENT_SUBS.get((trend_regime_type, sec_type), ())
    return tuple(
        s for s in _SUBS_BY_TYPE[trend_regime_type] if s not in absent)


def rule_of(trend_regime_type: str,
            trend_regime_sub_type: str) -> TrendRegimeRule:
    """The GENERAL rule document of a (trend-regime type, sub type) pair."""
    return _RULES[(trend_regime_type, trend_regime_sub_type)]


def rules_of(trend_regime_type: str, sec_type: str) -> list[TrendRegimeRule]:
    """The rules a scope carries under a trend-regime type, in sub-type
    order."""
    return [
        rule_of(trend_regime_type, s)
        for s in subs_of(trend_regime_type, sec_type)
    ]


def _row(sec_type: str, rule: TrendRegimeRule) -> dict:
    """One GENERAL row's payload (the write boundary): the label codes,
    the rule's class name, the document and its (empty) params."""
    return {
        "sec_type": SEC_TYPE_CODE[sec_type],
        "code": GENERAL_CODE,
        "trend_regime_type": TREND_REGIME_TYPE_CODE[rule.trend_regime_type],
        "trend_regime_sub_type":
            TREND_REGIME_SUB_TYPE_CODE[rule.trend_regime_sub_type],
        "rule_entry": type(rule).__name__,
        "rules": rule.model_dump(mode="json"),
        "params": NO_PARAMS,
    }


class TrendRegimesRules:
    """The general rule rows the pipeline writes — one per (sec_type,
    trend_regime_type, trend_regime_sub_type) the registry carries for the
    scope."""

    @staticmethod
    def rows(sec_types: tuple[str, ...]) -> list[dict]:
        out: list[dict] = []
        for st in sec_types:
            for t in _TYPES_BY_SEC_TYPE[st]:
                for rule in rules_of(t, st):
                    out.append(_row(st, rule))
        return out

    @staticmethod
    def types_of(sec_type: str) -> tuple[str, ...]:
        """The trend-regime types a sec_type carries a rule for."""
        return _TYPES_BY_SEC_TYPE[sec_type]


def _deleted_row_count(status: str) -> int:
    """asyncpg's DELETE status string ('DELETE 12') -> the row count."""
    try:
        return int(status.rsplit(" ", 1)[-1])
    except (ValueError, IndexError):
        return 0


# -- the pipeline step -------------------------------------------------------

class TrendRegimesRulesStep:
    """Writes the GENERAL rule rows of analysis_signals.trend_regimes_rules
    (the trend-regimes pipeline's rule step): an idempotent per-row upsert
    through the sql_writes action file, then a RECONCILE PURGE — the
    general rows of (sec_type, trend_regime_type[, trend_regime_sub_type])
    combos the registry no longer carries are deleted (the registry is
    this module's _RULES map + its per-scope sub types, so a dropped type
    or sub type must not linger as a current-state rule). ``conn`` is the
    run's write connection; ``sec_types`` the scopes the run covers."""

    _ACTION = ("analysis/analysis_signals/trend_regimes/rules/"
               "trend_regimes_rules/upsert_general")
    _PURGE_ACTION = (
        "analysis/analysis_signals/trend_regimes/rules/trend_regimes_rules/"
        "purge_uncarried_general")
    _PURGE_SUBS_ACTION = (
        "analysis/analysis_signals/trend_regimes/rules/trend_regimes_rules/"
        "purge_uncarried_subs")

    def __init__(self, conn) -> None:
        self._conn = conn

    async def write(self, sec_types: tuple[str, ...]) -> int:
        """Returns the number of general rule rows written."""
        rows = TrendRegimesRules.rows(sec_types)
        for row in rows:
            write = render_sql_write(
                self._ACTION,
                row["sec_type"], row["code"],
                row["trend_regime_type"], row["trend_regime_sub_type"],
                row["rule_entry"],
                json.dumps(row["rules"], ensure_ascii=False),
                json.dumps(row["params"], ensure_ascii=False),
            )
            await self._conn.execute(write.sql, *write.params)
        n_purged = await self._purge_uncarried(sec_types)
        logger.info("[trend_regimes:rules] %d general rule rows -> %s "
                    "(no params)%s", len(rows), RULES_TABLE,
                    f"; {n_purged} uncarried general row(s) purged"
                    if n_purged else "")
        return len(rows)

    async def _purge_uncarried(self, sec_types: tuple[str, ...]) -> int:
        """Deletes the GENERAL rule rows the registry no longer carries,
        at BOTH grains: the (sec_type, trend_regime_type) combos no rule
        covers and, within a carried type, the sub types no rule covers
        for that scope."""
        n = 0
        for st in sec_types:
            sec_code = SEC_TYPE_CODE[st]
            types = _TYPES_BY_SEC_TYPE[st]
            keep_types = sorted(TREND_REGIME_TYPE_CODE[t] for t in types)
            write = render_sql_write(self._PURGE_ACTION,
                                     sec_code, keep_types)
            result = await self._conn.execute(write.sql, *write.params)
            n += _deleted_row_count(result)
            # within each carried type, drop the subs the scope's rules
            # do not cover
            for t in types:
                keep_subs = sorted(
                    TREND_REGIME_SUB_TYPE_CODE[r.trend_regime_sub_type]
                    for r in rules_of(t, st))
                write = render_sql_write(self._PURGE_SUBS_ACTION,
                                         sec_code,
                                         TREND_REGIME_TYPE_CODE[t],
                                         keep_subs)
                result = await self._conn.execute(write.sql, *write.params)
                n += _deleted_row_count(result)
        return n
