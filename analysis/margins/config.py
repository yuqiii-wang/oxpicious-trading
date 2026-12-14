"""Configuration constants for analysis.margins.

Centralizes the table names and the universe-filter cutoff so the
pipeline modules share a single source of truth.

Cleaned up in the margin reduction: margin_industry_correlation was DROPPED;
margin_tech_stats / margin_industry_stats / margin_changes schemas were
reduced to the columns that margin-trends detection + UI actually consume.
"""
from __future__ import annotations

# ---- Target tables (analysis schema) -------------------------------------
TABLE_TECH_STATS = "analysis.margin_tech_stats"
TABLE_INDUSTRY_STATS = "analysis.margin_industry_stats"
TABLE_INDEX_SERIES = "analysis.margin_index_series"
TABLE_CHANGES = "analysis.margin_changes"

# ---- Source tables (stats schema) ----------------------------------------
# Both have the SAME column names: rz_balance, rz_buy (rongzi / 融资 only).
# rq_* (sec borrow) is intentionally excluded per spec.
SRC_TABLE_ETF = "stats.etf_liquidity_margin"
SRC_TABLE_STOCK = "stats.stock_liquidity_margin"

# sec_type values materialized in margin_tech_stats.
SEC_TYPES = ["etf", "stock"]

# ---- Universe filter -----------------------------------------------------
# Only securities with at least one non-zero rz_balance row in the LAST
# CALENDAR MONTH are materialized. 30 calendar days ≈ 22 trading days —
# wide enough to survive long weekends / holidays, narrow enough to drop
# stale / delisted / suspended names.
UNIVERSE_RECENT_DAYS = 30

# Minimum daily rz_balance (yuan) for an ETF to be included in the analysis
# universe. ETFs with daily margin < this threshold have too little rongzi
# activity to produce meaningful slope / zscore signals — they add
# noise without information. Applies to ETF sec_type only (stocks typically
# have much larger margin balances). 1,000,000 = 1 million yuan (100万).
MIN_ETF_DAILY_MARGIN_YUAN = 1_000_000

# ---- Trailing-rewrite window (incremental runs) --------------------------
# The margin CSVs land T+1 and repair late (the source's own gap detector
# re-reads a date once its CSV lands), so the newest analysis dates are
# always built from incomplete data — and the missing-date probe compares
# "date present vs absent", so those rows are never revisited. The N most
# recent DISTINCT source dates are therefore ALWAYS recomputed + upserted
# on an incremental run: late-landing source rows replace the
# interpolated / trailing-held estimates within a night or two. (The
# 2026-12-12 study — temp_scripts/margin_interp_study3.py — showed
# industry-table holes 11-19..12-09 persisting while the source had been
# healthy all along; a one-time --force rebuild heals history, this window
# keeps the frontier honest.)
TRAILING_REWRITE_DATES = 6

# Calendar-day expansion of the incremental index-series FETCH window
# around the target dates (both sides). The member-level interpolation is
# positional — a target date's bridged values need the neighboring dates'
# real rows as anchors — so the fetch must reach INTERP_SPAN + TRAILING
# rows beyond the targets (10 + 5 rows ≈ 3 weeks) and the computed output
# is filtered back to the targets before the write.
INTERP_FETCH_EXPAND_DAYS = 20

# ---- Source tables for missing-date detection ----------------------------
# Maps each sec_type to the list of tables whose DISTINCT date column
# forms the "expected" set. For etf/stock these are the raw margin tables;
# for index it's the margin_index_series TABLE (built by Python
# vectorization — see build_margin_index_series); for industry it's the
# margin_industry_stats TABLE (the SUM aggregate the industry curve reads).
SEC_TYPE_SOURCE_TABLES: dict[str, list[str]] = {
    "etf": [SRC_TABLE_ETF],
    "stock": [SRC_TABLE_STOCK],
    "index": [TABLE_INDEX_SERIES],
    "industry": [TABLE_INDUSTRY_STATS],
}

# ---- margin_tech_stats: numeric columns for sanitize_for_db_insert ------
# REDUCED to the two regime-detection columns consumed by the
# margin_changes trend episode detection.
TECH_STATS_NUMERIC_COLS: list[str] = [
    "margin_balance_slope_ma5",
    "margin_balance_slope_zscore_20d",
]

# Column order for COPY-insert into margin_tech_stats (matches the table
# schema). Shared by the index path and _run_sec_type.
TECH_STATS_INSERT_COLUMNS: list[str] = [
    "sec_type", "code", "date",
    "margin_balance_slope_ma5",
    "margin_balance_slope_zscore_20d",
]

# ---- margin_industry_stats: insert columns (sums + member norms) --------
INDUSTRY_STATS_INSERT_COLUMNS: list[str] = [
    "date", "industry_id", "industry_label",
    "stock_margin_balance", "etf_margin_balance",
    "stock_margin_buy", "etf_margin_buy",
    "stock_margin_balance_norm", "etf_margin_balance_norm",
    "stock_margin_buy_norm", "etf_margin_buy_norm",
]
INDUSTRY_STATS_NUMERIC_COLS: list[str] = [
    "stock_margin_balance", "etf_margin_balance",
    "stock_margin_buy", "etf_margin_buy",
    "stock_margin_balance_norm", "etf_margin_balance_norm",
    "stock_margin_buy_norm", "etf_margin_buy_norm",
]

# ---- margin_index_series: insert columns (Python-vectorized build) -------
INDEX_SERIES_INSERT_COLUMNS: list[str] = [
    "index_code", "industry_id", "date",
    "index_margin_balance", "index_margin_buy",
    "n_constituents", "n_with_balance",
]
INDEX_SERIES_NUMERIC_COLS: list[str] = [
    "index_margin_balance", "index_margin_buy",
    "n_constituents", "n_with_balance",
]

# ---- analysis.analysis_identity descriptions -----------------------------
# The interpolation note shared by all four descriptions (2026-12-12,
# user-directed "in analysis margin they should be smoothed/interpolated"):
_INTERPOLATION_NOTE: str = (
    "Member series are INTERPOLATED before aggregation (analysis-layer "
    "smoothing — the SRC stats tables stay raw): each code's rz_balance / "
    "rz_buy runs of NULL/0 are bridged by linear interpolation when the "
    "anchor distance is <= 10 rows and held forward from the last valid "
    "value for up to 5 trailing rows (the T+1/T+2 CSV publication lag), "
    "so the curves neither dip to 0 nor break at build-time holes; "
    "incremental runs also re-derive the 6 most recent source dates "
    "(trailing-rewrite window) so late-landing source rows replace the "
    "estimates."
)

TECH_STATS_DESCRIPTION: str = (
    "Per-(sec_type, code, date) regime-detection input for "
    "analysis.margin_changes trend detection: margin_balance_slope_ma5 "
    "(segmentation signal) + margin_balance_slope_zscore_20d "
    "(significance filter). SECTIONED (2026-10-19): the curve is cut at "
    "null-balance gaps (first valid row after a 0/NULL run) and at "
    "contributing-membership changes on aggregate curves (industry "
    "member count, index n_with_balance) — the daily slope is NULL on a "
    "boundary row and the MA5/MA20/STD20 windows never mix slopes from "
    "different sections, so no rise/drop is attributed across a "
    "boundary. sec_type ∈ {etf, stock, index, industry} "
    "('index' aggregated from analysis.margin_index_series TABLE; "
    "'industry' from the margin_industry_stats SUM aggregate — "
    "code = industry_id). " + _INTERPOLATION_NOTE + " RONGZI only. Built "
    "by analysis.margins (truncate-then-recompute); all INSERTs in "
    "Python per project rule."
)

INDEX_SERIES_DESCRIPTION: str = (
    "Per-(index_code, date) weighted-average RONGZI (融资) margin series "
    "MATERIALIZED as a table (was a VIEW — aggregation moved to Python "
    "vectorization). Branch 1 (stock-based): Σ(rz_* × "
    "parent_index_weight) / Σ(parent_index_weight) over stock "
    "constituents. Branch 2 (ETF-proxy): weighted-average over TRACKING "
    "ETFs for indices with NO stock constituents (weight COALESCE 1.0). "
    "Source of the 'index' attribution series for the Margin Trends page "
    "+ sec_type='index' histories for margin_changes detection. "
    + _INTERPOLATION_NOTE + " RONQIN EXCLUDED. Built by analysis.margins "
    "(truncate-then-recompute); all INSERTs in Python per project rule."
)

INDUSTRY_STATS_DESCRIPTION: str = (
    "Per-(date, industry_id) aggregation of stock AND ETF RONGZI (融资) "
    "margin flows: stock/etf margin_balance + margin_buy SUMs plus the "
    "*_norm member AVERAGES (AVG rz_* over members with a non-NULL "
    "non-zero value that date — the per-member-normalized curve behind "
    "the Margin Trends raw-vs-normalized toggle, plotted as "
    "SUM(stock_norm+etf_norm)). A 0 SUM is stored as NULL — 0/NULL means "
    "no member contributed on that date (missing data), never a genuine "
    "zero-margin day — so the UI series breaks the line instead of "
    "dipping to 0 (with the member-level interpolation, 0/NULL now only "
    "survives where every member is missing beyond the bridge/hold "
    "bounds). Drives the margin-trends themes industry universe AND "
    "the 'industry' attribution series (sec_type='industry', "
    "SUM(stock+etf) = the industry's own margin curve) + trend detection. "
    + _INTERPOLATION_NOTE + " RONGZI only. Built by analysis.margins "
    "(truncate-then-recompute); all INSERTs in Python per project rule."
)

# ---- analysis.analysis_identity registration -----------------------------
ANALYSIS_NAMES = [
    "margin_tech_stats",
    "margin_industry_stats",
    "margin_index_series",
    "margin_changes",
]
