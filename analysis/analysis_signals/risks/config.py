"""Config for analysis.analysis_signals.risks — one frozen config: the
table, the risk type codes, the trailing-rank windows and the
identity-registry copy live here. The trailing-rank windows are
IMPORTED from analysis.analysis_signals.valuation.config so the
Valuation and Risks pages' percentile reads stay comparable (single
source of truth)."""
from __future__ import annotations

from dataclasses import dataclass

from _common.labels import RISK_SUB_TYPE_CODE, RISK_TYPE_CODE, SEC_TYPE_CODE
from analysis.analysis_signals.valuation.config import (
    PE_MIN_OBS as RISK_MIN_OBS,
    PE_WINDOW as RISK_WINDOW,
)

# --- output table (database/sql/analysis/analysis_signals/risk.sql) --------
TABLE = "analysis_signals.risk"
ANALYSIS_NAME = "risks"
ANALYSIS_DESCRIPTION = (
    "The Analysis Signals 'Risks' page's substrate (run scope: every "
    "code of the enabled sec_types its risk type publishes for — "
    "risk type 0 margin: the margin financing balance 融资余额 in yuan "
    "as its EMA6 (2026-12-12, user-directed \"use ema6 margin rather "
    "than pure margin, do replacement\" — the Margin Trends page's "
    "ema6 overlay construction: span 6, adjust=False, over the STABLE "
    "rows of analysis.margin_industry_stats' per-member-NORMALIZED "
    "STOCK balance (the stock *_norm side alone — 2026-12-12, "
    "user-directed \"for industry, let use stock margin, not etf\" — "
    "the industry curve reads its stock margin members only, the ETF "
    "side stays out); member-change (the STOCK side's member count) "
    "and null-curve dates are "
    "excluded and carry no row, on the industry scope's stock-"
    "NORMALIZED curve AND — 2026-12-12, user-directed \"for analysis "
    "signals risk margin, only industry and exchange are included, "
    "remove other scopes\" — the EXCHANGE scope's official market-wide "
    "totals (analysis.exchange_margin_summary's rz_balance, codes "
    "'SS' / 'SZ'; no membership, so every non-null curve date is "
    "stable) and — 2026-12-17, user-directed \"add mean value of two "
    "exchanges' margin curve in every industry 2nd plot\" — the "
    "MARKET-WIDE MEAN curve (sub_type 1 exchange_mean, code 'MEAN'): "
    "the arithmetic mean of the two venues' rz_balance totals on the "
    "dates BOTH publish, as its EMA6 + rank — a substrate curve, no "
    "rule row, never plotted (its consumer is the continuous kernel\'s "
    "market-wide risk dim; the industry margin view\'s SECOND CHART "
    "reads the two venues\' own curves); margin rides "
    "no other scope; risk type 1 "
    "roof_floor_gap (2026-12-12), EIGHT sub-type rules off the ONE "
    "ma-spread source analysis.mov_ave_spreads_roof_and_floor_lines "
    "(the rolling window min/max recomputed exactly like the MA-Spread "
    "page's Roof/Floor Gaps read's gap CTE — the position rules at "
    "config.POSITION_RULES' day ranges, the slope rules at "
    "config.SLOPE_RULES'), FOUR range_position rules (2026-12-13, "
    "user-directed \"for Roof/Floor Gaps · range position, also split "
    "to 60d, 120d, 252d and 504d to map Roof/Floor Gaps · slope\" — "
    "the single-window range_position sub type retired with the "
    "split) = the close's position inside its trailing roof/floor "
    "close range of THAT window in percent 0..100 (the two gap lines "
    "folded — 0 = the window floor, 100 = the window roof; a flat "
    "window has no row) and FOUR slope rules (2026-12-12, "
    "user-directed \"under the Roof/Floor Gaps implement another sub "
    "type for slope, keep the current range position\", then \"the "
    "since extreme should have multiple days, e.g., 60d, 120d, 252d, "
    "2y, etc, should build as in diff sub type rules per day "
    "range\") = the SIGNED SLOPE gauge, the pace off the ACTIVE "
    "extreme in percent per session — +(close − window_min)/"
    "window_min × 100 / sessions-since-the-min in the upper half of "
    "the range (position ≥ 50), −(window_max − close)/window_max × "
    "100 / sessions-since-the-max in the lower half; positive = "
    "climbing, negative = falling, magnitude = steepness. BOTH "
    "families ship ONE rule per day range, codes ascending by window "
    "and mapping 1:1 (60d / 120d / 252d / 504d). THE CURVE GRAIN IS "
    "THE RULE GRAIN: risk_sub_type is a PK member of "
    "analysis_signals.risk (2026-12-12), each sub type its own curve "
    "+ own-history trailing percentile rank (756 / min 252, imported "
    "from valuation; NULL inside the warm-up head), on the etf / "
    "index / stock scopes and — 2026-12-12, user-directed \"update "
    "for industry as well\" — the industry composite scope (whose "
    "margin curves stay; its run code list is the UNION of its two "
    "data-defined carriers, the normalized margin universe and the "
    "ma-spread roof/floor one)): per (sec_type, code, date, "
    "risk_type, risk_sub_type) the risk LEVEL plus its own-history "
    "trailing percentile rank. "
    "The rules step writes the page's rule rows "
    "(analysis_signals.risk_rules: one rule per risk type x risk sub "
    "type, each naming its risk curve, its high / low sides and its "
    "forecast evaluation); the evaluation step writes "
    "analysis_signals.risk_performance — the DATED FORECAST RUNS at a "
    "month-end stride across 1y / 2y / 3y / 5y on both the curve and "
    "the security's underlying price movement curve (reused from "
    "ValuationSources; empty below one month of rows)"
)

# --- risk types (static.label_dim 'risk_type') -----------------------------
# The page's TYPE pick — WHICH risk measure a rule's curve reads.
TYPE_MARGIN = RISK_TYPE_CODE["margin"]
TYPE_ROOF_FLOOR_GAP = RISK_TYPE_CODE["roof_floor_gap"]
# 2 trend (2026-12-16): the trend-structure type — the current rise/fall
# leg's monotonicity off analysis.trend_days; the equity scopes only.
TYPE_TREND = RISK_TYPE_CODE["trend"]

# --- the risk sub types (static.label_dim 'risk_sub_type') -----------------
# WHICH RULE the curve carries — the curve grain IS the rule grain
# (2026-12-12): risk_sub_type is a PK member of analysis_signals.risk.
SUB_BALANCE = RISK_SUB_TYPE_CODE["balance"]
# 1 exchange_mean (2026-12-17, user-directed "add mean value of two
# exchanges' margin curve in every industry 2nd plot") — the margin
# type's MARKET-WIDE MEAN curve: the arithmetic mean of the two venues'
# official rz_balance totals on the dates BOTH publish, as its EMA6 +
# own-history trailing rank. A SUBSTRATE curve, never a rule: it rides
# no rule row, no sides, no forecast evaluation — it is the industry
# margin charts' reference overlay — REVERTED the same day, the
# view's second chart reads the two venues' own curves instead) — its
# consumer is the continuous kernel's market-wide risk dim
# (risk.margin.exchange_mean).
SUB_EXCHANGE_MEAN = RISK_SUB_TYPE_CODE["exchange_mean"]
# 10 leg_monotone (2026-12-16, the trend type's only sub type).
SUB_LEG_MONOTONE = RISK_SUB_TYPE_CODE["leg_monotone"]

# --- the exchange-mean curve's storage identity -----------------------------
# The market-wide mean curve is ONE series, stored under the exchange
# scope's own 'MEAN' code (the venues 'SS' / 'SZ' are its DERIVERS, not
# its storage; the codes mirror analysis.exchange_margin_summary's CHECK
# vocabulary — the mean is an OUTPUT identity, never a run-scope filter).
MARGIN_MEAN_CODE = "MEAN"
MARGIN_MEAN_SOURCES: tuple[str, ...] = ("SS", "SZ")

# --- the roof_floor_gap type's base window ----------------------------------
# The FAMILY's base period in trading days (252 — the Gaps UI row's 1y
# chip; WHICH of the ma-spread roof/floor lines table's periods {20,
# 60, 120, 252, 504, 756, 1260} the original single range_position
# rule folded). SINCE THE 2026-12-13 SPLIT the per-rule windows live
# in POSITION_RULES / SLOPE_RULES below — this constant remains the
# steps' base-class default ``source_window`` and the pipeline's
# fallback fetch window for a rule that names none (the margin scope's
# arm passes it, unused). The SQL readers of these windows —
# database/sql_views/analysis/analysis_signals/risks/incremental/
# risk_missing_keys.sql and data_viz/api/services/analysis/signals/
# risks/curves/source_frontier.sql — take the window as a rendered
# arg, passed per rule by the pipeline / the API service.
GAP_WINDOW = 252

# --- the RANGE-POSITION rules' day ranges (2026-12-13) ----------------------
# The close-in-range POSITION gauge ships ONE sub-type rule per day
# range (user-directed "for Roof/Floor Gaps · range position, also
# split to 60d, 120d, 252d and 504d to map Roof/Floor Gaps · slope" —
# the single-window `range_position` = static.label_dim code 1 retired
# with the split, its rows purged and rebuilt at the new codes): each
# entry is (static.label_dim 'risk_sub_type' label, the window in
# trading days) — codes ascending by window, mapping the slope
# family's day ranges 1:1. A rule's source is the ma-spread roof/floor
# lines table's rows at its OWN period; the window frame clamps at the
# series head like the slope rules'. TO ADD A RANGE: a label row
# (three mirrors) + one entry here.
POSITION_RULES: tuple[tuple[str, int], ...] = (
    ("range_position_60d", 60),
    ("range_position_120d", 120),
    ("range_position_252d", 252),
    ("range_position_504d", 504),
)

# --- the SLOPE rules' day ranges (2026-12-12) -------------------------------
# The since-extreme SLOPE gauge ships ONE sub-type rule per day range
# (user-directed "the since extreme should have multiple days, e.g.,
# 60d, 120d, 252d, 2y, etc, should build as in diff sub type rules per
# day range"): each entry is (static.label_dim 'risk_sub_type' label,
# the window in trading days) — codes ascending by window, mapping the
# position family's day ranges 1:1. A rule's source is the ma-spread
# roof/floor lines table's rows at its OWN period; the window frame
# clamps at the series head like the position rules'. TO ADD A RANGE:
# a label row (three mirrors) + one entry here.
SLOPE_RULES: tuple[tuple[str, int], ...] = (
    ("slope_60d", 60),
    ("slope_120d", 120),
    ("slope_252d", 252),
    ("slope_504d", 504),
)

# --- the slope rules' sign boundary ------------------------------------------
# The signed slope reads the pace off the floor (positive) while the
# close sits in the UPPER half of its window's range (range position >=
# this) and the negated pace off the roof below it. 50 = the midpoint.
SLOPE_SIGN_POS = 50.0

# --- the sec_types the pipeline covers, in run order -----------------------
# The EXCHANGE scope is back 2026-12-12 (user-directed "for analysis
# signals risk margin, only industry and exchange are included, remove
# other scopes" — the margin type rides industry AND exchange again,
# the two venues' official market-wide totals; it stays off the equity
# scopes). Exchange carries MARGIN ONLY — no other risk type.
SEC_TYPES = ("index", "etf", "stock", "industry", "exchange")


@dataclass(frozen=True)
class RiskConfig:
    """Every knob of the risk steps (the defaults ARE the shipped
    definitions documented in the table's DDL)."""

    window: int = RISK_WINDOW
    min_obs: int = RISK_MIN_OBS


# The row contract of analysis_signals.risk (every step emits frames in
# this column order; the writers project onto it). ONE row per
# (risk_type, risk_sub_type) valid (>0) source level — `value` NOT
# NULL, `pct_rank` NaN (-> NULL) inside the trailing window's warm-up
# head.
OUT_COLUMNS = ("sec_type", "code", "date", "risk_type", "risk_sub_type",
               "value", "pct_rank")

SEC_TYPE_CODES = {st: SEC_TYPE_CODE[st] for st in SEC_TYPES}
