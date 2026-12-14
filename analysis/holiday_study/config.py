"""Config for analysis.holiday_study — the sec_type source mapping, the
closure taxonomy's two thresholds and the study's session constants
(single source; the DDL headers under database/sql/analysis/holiday_*.sql
mirror the definitions).

The RUN SCOPE within a sec_type is never a constant here: it is the
passed ``--codes`` argument (``_common.code_scope.CodeScope``).
"""
from __future__ import annotations

from dataclasses import dataclass


# ---------------------------------------------------------------------------
#  Per-sec_type source mapping — each security sec_type's bars table,
#  its percent-change column and the table carrying its trading amount
#  (all passed to the pipeline's SQL views as fragment args).
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class SecTypeSources:
    """One security sec_type's source tables + return column."""

    bars_table: str
    ret_col: str
    amt_table: str


SEC_TYPE_SOURCES: dict[str, SecTypeSources] = {
    "etf": SecTypeSources(
        bars_table="stats.etf_basic_stats",
        ret_col="pct_change",
        amt_table="stats.etf_liquidity_margin",
    ),
    "index": SecTypeSources(
        bars_table="stats.index_basic_stats",
        ret_col="change_pct",
        amt_table="stats.index_basic_stats",
    ),
    "stock": SecTypeSources(
        bars_table="stats.stock_basic_stats",
        ret_col="pct_change",
        amt_table="stats.stock_liquidity_margin",
    ),
}

# The sec_types a run covers when --sec-type is not passed. Index only —
# the weekly tier names the others explicitly (its stock step passes
# --codes important: user-directed 2026-12-06, only the important stocks
# are used for computation). The universe resolver and per-sec_type
# sources are wired for all three; widening = passing the sec_type.
ENABLED_SEC_TYPES: tuple[str, ...] = ("index",)

# The sec_types whose scope MUST be passed: a bare run over the stock
# universe is refused (--codes all says it deliberately) — the ~7,000
# codes are never an implicit default.
SCOPE_REQUIRED_SEC_TYPES: frozenset[str] = frozenset({"stock"})

# ---------------------------------------------------------------------------
#  Closure taxonomy (user-directed 2026-12-13)
# ---------------------------------------------------------------------------
# A public-holiday closure closing at least this many SESSIONS is a long
# holiday by its own length — a full trading week off (the 春节 / 国庆
# golden weeks; the 5-day 劳动节 closes 3 sessions and stays short, which
# the evidence study's per-festival turnover agrees with).
LONG_MIN_CLOSED_SESSIONS = 5

# Two holiday closures with FEWER than this many sessions strictly
# between them are ONE long-holiday event: people take fewer than five
# leave days to bridge them into one long break and are less vigilant
# across the whole span (2026 中秋 -> 国庆, three sessions apart).
BRIDGE_MAX_GAP_SESSIONS = 5

# Sessions before the published calendar's first day, used only so the
# calendar's first closure has a known eve (the published table covers
# whole years; no closure is expected in the lead-in).
LEAD_IN_DAYS = 10

# ---------------------------------------------------------------------------
#  Study constants
# ---------------------------------------------------------------------------
# Incremental runs rewrite the newest this many sessions besides the
# missing ones — bar arrival is staggered (about 310 of 523 index codes
# land their newest bar a day late), so a session written on its own
# night can carry an incomplete cross-section.
REFRESH_SESSIONS = 10

# amt_vs_ma20: turnover vs the mean of the PRIOR this many sessions
# (at least AMT_MA_MIN_OBS of them observed), in signed fraction.
AMT_MA_WINDOW = 20
AMT_MA_MIN_OBS = 10

# Calendar days of turnover read before the earliest candidate session —
# AMT_MA_WINDOW sessions always sit inside it.
AMT_LOOKBACK_DAYS = 90

# The trimmed mean leaves out returns of |ret| >= this many percent
# (mirrors the cross_section_daily sql view's filter).
TRIM_ABS_PCT = 20
