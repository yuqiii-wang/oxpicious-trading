"""Config for analysis.analysis_signals.trend_regimes — the rule table and
the identity-registry copy. The pipeline computes nothing (the page's
underlying stores are imported, never recomputed), so unlike the
valuation / risks configs there are no windows or knobs here: the rule
documents in rules.py ARE the definition."""
from __future__ import annotations

# --- output table (database/sql/analysis/analysis_signals/
#     trend_regimes_rules.sql)
RULES_TABLE = "analysis_signals.trend_regimes_rules"

ANALYSIS_NAME = "trend_regimes"
# The identity registry's detail_name: the one table this tier owns.
ANALYSIS_DETAIL_NAME = "trend_regimes_rules"
ANALYSIS_DESCRIPTION = (
    "The Analysis Signals 'Trends & Regimes' page's RULE DOCUMENTS "
    "(analysis_signals.trend_regimes_rules — one general rule per "
    "(sec_type, trend_regime_type, trend_regime_sub_type), the valuation "
    "rules' shape). The page DESCRIBES THE DAY SIGNAL META: the price "
    "trend (analysis.trend_days) + the market regime (stats."
    "market_regimes) and the five-leg MA-chain alignment (analysis."
    "mov_ave_spreads_detail) — the per-(security, day) context states "
    "the signal rules split on. The underlying stores are IMPORTED, "
    "never recomputed: this tier owns no substrate table and computes "
    "nothing; the page reads the owning pipelines' tables through the "
    "API's sql views (GET /api/analysis/signals/trend-regimes/"
    "{rules,series})"
)

# --- the sec_types the pipeline covers, in run order -----------------------
# The rules registry states which sub types each scope carries (the
# industry scope has no trend rule — analysis.trend_days holds no industry
# rows).
SEC_TYPES = ("index", "etf", "stock", "industry")
