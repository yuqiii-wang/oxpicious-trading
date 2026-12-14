"""Configuration constants for analysis.margins.industry_stocks.

The composition-based industry STOCK margin build (see the package
docstring). Source/universe/interpolation constants are IMPORTED from
analysis.margins.config — the two builds share the same SRC table, the
same active-rongzi admission and the same member-level interpolation
contract, so they can never drift apart.
"""
from __future__ import annotations

from analysis.margins.config import (
    SRC_TABLE_STOCK,
    TRAILING_REWRITE_DATES,
    INTERP_FETCH_EXPAND_DAYS,
)

# ---- Target table (analysis schema) ---------------------------------------
TABLE = "analysis.margin_industry_stock_composition"

# ---- Source (re-exported for the fetchers / missing-date detection) -------
SRC_TABLE = SRC_TABLE_STOCK

# ---- Insert columns (mirror margin_industry_stats' stock side) ------------
INSERT_COLUMNS: list[str] = [
    "date", "industry_id", "industry_label",
    "stock_margin_balance", "stock_margin_buy",
    "stock_margin_balance_norm", "stock_margin_buy_norm",
]
NUMERIC_COLS: list[str] = [
    "stock_margin_balance", "stock_margin_buy",
    "stock_margin_balance_norm", "stock_margin_buy_norm",
]

# ---- VRAM-fit chunking (compute.py) ---------------------------------------
# The history x membership merge fans out per industry (a broadly-held
# stock contributes to every industry whose member indices hold it), so
# the merged intermediate scales with the composition universe. Industries
# are batched (a batch NEVER splits an industry — cuts ride group edges)
# so each batch's merged frame fits the VRAM budget; each member's
# CONTRIBUTING history-row count (its interpolated frame share) is the
# work unit, and the budget comes from the free-VRAM probe at run time
# (the vram-chunking sizing model — never a hardcoded row count).
# n_numeric_cols estimate for the merged intermediate: rz_balance,
# rz_buy, the two __*_pos norm inputs, industry_code + groupby workspace.
_CHUNK_NUMERIC_COLS = 6

# ---- analysis.analysis_identity registration ------------------------------
IDENTITY_NAME = "margin_industry_stock_composition"

IDENTITY_DESCRIPTION: str = (
    "Per-(date, industry_id) aggregation of STOCK RONGZI (融资) margin "
    "flows over the industry's ASSIGNED-INDEX COMPOSITIONS (the "
    "stats.industry_basic_stats membership pattern — DISTINCT "
    "(industry_id, stock_code) union of member indices' composition "
    "snapshots, temporal extrapolation, intersected with the active-rongzi "
    "universe): stock_margin_balance/buy SUMs plus the *_norm member "
    "AVERAGES (AVG over members with non-NULL non-zero rz_*). A stock in "
    "several member indices counts once per industry; a stock spanning "
    "several industries contributes to each (unlike margin_industry_stats' "
    "per-stock primary-industry mapping). Member series are INTERPOLATED "
    "before aggregation (analysis-layer smoothing; the SRC stats tables "
    "stay raw — linear bridges across <= 10-row NULL/0 runs, trailing "
    "hold <= 5 rows over the T+1/T+2 publication lag), so a 0 SUM is "
    "stored as NULL only where every member is missing beyond the bounds "
    "(still = no member contributed, never a genuine zero-margin day). "
    "Serves the Margin Trends 'industry' attribution Stock category. "
    "RONGZI only. Built by analysis.margins.industry_stocks (incremental "
    "+ trailing-rewrite window / --force truncate-then-recompute); all "
    "INSERTs in Python."
)
