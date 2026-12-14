"""Core pipeline constants for analysis.mov_ave_spread.

Moving-Average Spread Analysis (ETF + Index + Stock + Industry).

Loads every business date's MA-gap values for every ETF, every index, and
every stock into the detail table analysis.mov_ave_spreads_detail (the
CORE gap/derivative/σ frame) and its same-grain trailing-stat companion
analysis.mov_ave_spreads_detail_trailing (2026-11-08 split).

The ``sec_type`` column discriminates the source universe. The columns
store the static.label_dim 'sec_type' codes 0-3 + 5 ('etf' | 'index' |
'stock' | 'industry' | 'macro'):
  - ETF   - price = COALESCE(stats.etf_adjustment.adj_close,
                             stats.etf_basic_stats.close);
            MAs from stats.etf_tech_stats.
  - Index - price = stats.index_basic_stats.close (indices have no
            adjustment table); MAs from stats.index_tech_stats.
  - Stock - price = stats.stock_basic_stats.close (no adjustment table);
            MAs from stats.stock_tech_stats (populated by
            builds.stock.tech_stats).
  - Industry - price = the REBASED-TO-100 composite close
            (stats.industry_basic_stats.mean_close, pool 'all' slice —
            code = industry_id); industry has NO *_tech_stats table, so
            the MA/EMA columns are computed by the pipeline itself over
            the composite series (fetch/source.py, the same
            compute_moving_averages / compute_emas helpers the builds
            use — min_periods=1, adjust=False, 6dp round). Gap ratios
            are scale-invariant, so the rebased composite is directly
            comparable to the raw-price sec_types.
  - Macro - price = the US + Global + CN macro series' level (code =
            stats.macro_classification.code): stats.macro_basic_stats
            (the global daily family), stats.us_index (SPX / IXIC /
            DJI / DXY), the US Treasury curve as the single 'ust'
            series (us_10y), the US overnight rates as 'sofr' / 'iorb',
            and the CN macro series (the PBoC policy side) through
            stats.v_cn_macro_series — rows on observation dates only, so
            a sparse series (LPR monthly, a tender amount) is analyzed at
            its own cadence. trading_amount is NULL (macro quote units
            are not CNY turnover) and there is NO macro tech_stats
            table — same in-pipeline MA/EMA derivation as industry.

9 gap pairs (canonical order):
  - 5 Price-vs-MA pairs:  gap = (price - maX) / maX,  X in {5, 20, 60, 120, 252}
  - 4 MA5-vs-MA pairs:    gap = (ma5  - maX) / maX,  X in {20, 60, 120, 252}
"""
ANALYSIS_NAME = "mov_ave_spread"
DETAIL_TABLE = "analysis.mov_ave_spreads_detail"
# The detail table's TRAILING-STAT companion (2026-11-08 split — one row
# per (sec_type, code, date), the SAME grain and PK: the 27 per-gap
# trailing stats ({gap}_pct_rank / _zscore / _verdict over the trailing
# 252-trading-day window). Written by the same detail pass as
# DETAIL_TABLE; the trading-amount columns the former wide detail table
# mirrored were dropped — their single home is TRADING_AMT_TABLE.
TRAILING_TABLE = "analysis.mov_ave_spreads_detail_trailing"
# Per-code summary of DETAIL_TABLE (see database/sql/analysis/mov_ave_spreads/
# 10_mov_ave_spreads_codes.sql) — maintained by the pipeline's
# steps/codes_summary.refresh_codes_summary() so the /mov-ave-spread/codes +
# /themes endpoints never aggregate the multi-million-row detail table at
# request time.
CODES_SUMMARY_TABLE = "analysis.mov_ave_spreads_codes"

DESCRIPTION = (
    "Moving-average spread analysis (ETF + Index + Stock + Industry). For "
    "each security (ETF, index, stock, or composite industry) and business "
    "date, computes 9 gap pairs (5 "
    "Price/MA + 4 MA5/MA) as gap_value = (short_value - long_value) / "
    "long_value, plus the derivatives of the 1-day leg (price) and the "
    "5/20-day MA legs — price_slope/price_curvature and ma{5,20}_slope / "
    "ma{5,20}_curvature, each a DIRECT diff of the series line "
    "(value[t] - value[t-1]; curvature = that slope's diff — not an "
    "average of the close-price diff; the 60/120/252-day derivatives "
    "were dropped across 2026-09, their slopes surviving only in-memory "
    "as trading_amt_ratios denominators) — computed per code "
    "ordered by date, plus 5 rolling "
    "population σ columns (std_5days / "
    "std_20days / std_60days / std_120days / std_252days) used for "
    "Bollinger-style envelopes (MA ± k×σ) around each Price/MA pair chart. "
    "The sec_type column discriminates the source universe; the columns "
    "store the static.label_dim 'sec_type' codes 0-3 + 5 ('etf' | 'index' "
    "| 'stock' | 'industry' | 'macro'). 'etf' uses "
    "COALESCE(etf_adjustment.adj_close, etf_basic_stats.close) for price "
    "and etf_tech_stats for MAs; 'index' uses index_basic_stats.close for "
    "price and index_tech_stats for MAs; 'stock' uses stock_basic_stats.close "
    "for price and stock_tech_stats for MAs; 'industry' (code = industry_id) "
    "uses the rebased-to-100 composite OHLC of stats.industry_basic_stats "
    "(pool 'all' slice) for price with the MAs/EMAs computed by the "
    "pipeline itself (no industry tech_stats); 'macro' (code = "
    "stats.macro_classification.code) uses the macro series' close — "
    "stats.macro_basic_stats (the global daily family), stats.us_index "
    "(SPX / IXIC / DJI / DXY), the US Treasury curve as the single "
    "'ust' series (us_10y), the US overnight rates as 'sofr' / 'iorb', "
    "and the CN macro series (the PBoC policy side) through "
    "stats.v_cn_macro_series — with trading_amount NULL (macro quote units "
    "are not CNY turnover) and the same in-pipeline MA/EMA derivation as "
    "industry. Detail table stores one "
    "row per (sec_type, code, date) with all 9 gap values + 6 "
    "derivative columns (price + ma5/20 x slope/curv) + 5 rolling σ "
    "columns; the 27 per-gap trailing stats (pct_rank / zscore / "
    "verdict) live in the same-grain companion "
    "analysis.mov_ave_spreads_detail_trailing (written in the same "
    "pass), and the trading-amount liquidity metrics in "
    "analysis.mov_ave_trading_amt."
)

# stats.*_tech_stats column names by MA window (identical for etf and index).
TECH_STATS_MA_COLUMNS = {
    5:   "ma5",
    20:  "ma20",
    60:  "ma60",
    120: "ma120",
    252: "ma252",
}

# stats.*_tech_stats EMA column names by EMA window. EMAs come from the same
# tech_stats tables as MAs — the TYPICAL EMA spans (2026-10-26, the
# typical-EMA study: 6 the A-share short + the classic MACD pair 12/26,
# which tech_stats carries since the same day). The EMA detail table's
# pair vocabulary covers exactly these (config/ema.py EMA_PAIRS); the
# SMA-convention windows stay in the Simple-MA section.
TECH_STATS_EMA_COLUMNS = {
    6:   "ema6",
    12:  "ema12",
    26:  "ema26",
}

# MA windows for which slope (1st derivative) is computed in the source
# frame. ALL 5 feed the trading_amt_ratios denominators
# (TRADING_AMT_PRICE_SLOPE_SOURCE_COLUMNS) in-memory; only the
# MA_DERIV_WINDOWS subset is persisted to the detail table.
MA_WINDOWS = (5, 20, 60, 120, 252)

# MA windows whose slope AND curvature are persisted to
# analysis.mov_ave_spreads_detail as ma{W}_slope / ma{W}_curvature
# (2026-09: derivatives trimmed twice — first 120/252, then everything —
# then restored for the 5/20-day legs: slope = maW[t] − maW[t−1], a
# DIRECT diff of the MA line (not an average of the close-price diff),
# curvature = that slope's diff. The MA-spread UI overlay reads these
# stored columns. ma60/120/252 slopes live on only in-memory as
# trading_amt_ratios denominators).
MA_DERIV_WINDOWS = (5, 20)

# 12 (ma_short, ma_long, gap_column_name) tuples in canonical order.
# ma_short = 0 is the price sentinel (short_value = price); ma_short = 5
# uses ma5. gap_column_name matches the column in
# analysis.mov_ave_spreads_detail. The 3 senior inter-MA legs (2026-11-09,
# the real-run round) complete the close>ma5>ma20>ma60>ma120>ma252 chain
# so any 排列/alignment construction derives from stored signs.
PAIRS = [
    (0, 5,   "price_vs_ma5"),
    (0, 20,  "price_vs_ma20"),
    (0, 60,  "price_vs_ma60"),
    (0, 120, "price_vs_ma120"),
    (0, 252, "price_vs_ma252"),
    (5, 20,  "ma5_vs_ma20"),
    (5, 60,  "ma5_vs_ma60"),
    (5, 120, "ma5_vs_ma120"),
    (5, 252, "ma5_vs_ma252"),
    (20, 60,  "ma20_vs_ma60"),
    (60, 120, "ma60_vs_ma120"),
    (120, 252, "ma120_vs_ma252"),
]

# The five canonical alignment legs (into PAIRS' gap names): the
# close>ma5>ma20>ma60>ma120>ma252 chain whose signs feed
# analysis.mov_ave_spreads_detail.alignment_score / alignment_state
# (the 排列 aggregate the deep-agent studies recomputed from raw MA
# columns; the ma_alignment label domain decodes the state).
ALIGNMENT_LEG_GAPS = (
    "price_vs_ma5",
    "ma5_vs_ma20",
    "ma20_vs_ma60",
    "ma60_vs_ma120",
    "ma120_vs_ma252",
)

# Trailing-window spread stats (2026-11-08) — the per-gap own-history
# anchoring materialized on analysis.mov_ave_spreads_detail_trailing as
# {gap}_pct_rank / {gap}_zscore / {gap}_verdict (semantics shared with
# study_kit.studies.spread_report / trailing_pct_rank / zscore, so
# sandbox studies can RETRIEVE instead of recomputing). Recorded build
# parameters: window 252 (min_periods=252, rank includes the current
# point), z ddof=1, verdict thresholds the rank's top/bottom decile.
SPREAD_TRAILING_WINDOW = 252
SPREAD_RANK_HIGH = 0.90
SPREAD_RANK_LOW = 0.10
GAP_COLUMNS = [name for _, _, name in PAIRS]
SPREAD_VERDICT_COLUMNS = [f"{name}_verdict" for name in GAP_COLUMNS]

# Security types computed by this script. The mov_ave-family sec_type
# columns store static.label_dim codes 0-3 + 5. Stock MAs come from
# stats.stock_tech_stats (populated by builds.stock.tech_stats); stock
# prices use stats.stock_basic_stats.close (no adjustment table for
# stocks). Industry (3) reads the composite pool-'all' slice of
# stats.industry_basic_stats through the stats.industry_identity view;
# its MA/EMA columns are computed in fetch/source.py. Macro (5) reads
# the US + Global + CN macro series (stats.macro_classification codes)
# through the stats.v_macro_series_identity view — stats.macro_basic_stats
# + stats.us_index + the US Treasury curve as the single 'ust' series
# (us_10y) + the US overnight rates as 'sofr' / 'iorb' + the CN macro
# series through stats.v_cn_macro_series — same in-pipeline MA/EMA
# derivation as industry.
SEC_TYPES = ("etf", "index", "stock", "industry", "macro")

# Identity table per sec_type - used by the recent-data pre-filter
# (fetch_codes_with_recent_data_async) to find codes with at least one row
# in the recent trading window (RECENT_TRADING_DAYS trading days — or the
# scope's RECENT_TRADING_DAYS_BY_SEC_TYPE below). A code with no recent data
# (delisted / suspended / never-traded) is excluded from the analysis
# universe entirely so its full history is skipped. industry resolves to
# the stats.industry_identity VIEW (database/sql/stats/industry_basic_stats
# — the (date, code=industry_id, name=industry_label) reshape of
# industry_basic_stats pool 'all', honoring the identity-table contract
# (pre-filter / missing-date detection / codes-summary name lookup).
# macro resolves to the stats.v_macro_series_identity VIEW (database/sql/
# stats/macro_series_identity.sql) — the same identity-shape union of
# stats.macro_identity + stats.us_index + stats.us_treasury-as-'ust' +
# stats.us_short_rate-as-'sofr'/'iorb' + stats.v_cn_macro_series.
SEC_TYPE_IDENTITY_TABLE = {
    "etf":   "stats.etf_identity",
    "index": "stats.index_identity",
    "stock": "stats.stock_identity",
    "industry": "stats.industry_identity",
    "macro": "stats.v_macro_series_identity",
}

# Recent-data pre-filter WINDOW per sec_type, in trading days — the width
# fetch_codes_with_recent_data_async measures back (its default,
# RECENT_TRADING_DAYS = 22 ~ one trading month, drops delisted / suspended
# securities). A scope missing here keeps that default. `macro` is wider:
# it carries month-end STATISTICAL series (the PBoC monthly statistics
# since 2026-12-05 — dated at the calendar month-end, published ~the 13th
# of the next month, landed by the 1st-of-the-month monthly pass; the
# overseas-holdings table reports one month earlier than the other four).
# Under that pass a monthly code's newest row is 25 trading days old
# mid-month, 45 on a month's last trading day, and the overseas codes'
# 67 (2026-12-05, over the 2027 calendar). Inside 22 such a code is
# OUTSIDE the active universe: an incremental run skips it, and a FORCE
# run purges its rows and recomputes only the active codes (the first
# scoped macro force computed 24 codes — none of the 37 new monthly
# ones). Three trading months + margin keep every monthly code active
# across its whole publication gap.
RECENT_TRADING_DAYS_BY_SEC_TYPE = {"macro": 70}

# The gap columns of analysis.mov_ave_spreads_detail are declared
# NUMERIC(10,6), whose absolute value must be < 10^4 (= 10000) after
# rounding to 6 decimal places - otherwise PostgreSQL raises
# NumericValueOutOfRangeError on insert. The gap columns (price_vs_maX,
# ma5_vs_maX) are ratios and stay well under this bound in practice.
# The PRICE-UNIT columns (the slope/curvature RAW differences and the σ
# columns) are declared NUMERIC(30,6) since the 2026-12-09 unit
# consolidation — the macro scope's closes are YUAN, so those derivatives
# reach ~1e13+ — and are guarded at NUMERIC_WIDE_MAX_ABS per column
# (steps/detail.py DETAIL_PRICE_UNIT_COLUMNS, steps/ema.py
# EMA_PRICE_UNIT_COLUMNS). Values at or beyond a column's bound are
# nulled before insert by _common.guards.null_if_overflow rather than
# dropped, so the row is still written with its other (valid) columns.
NUMERIC_MAX_ABS = 10000.0

# Wider bound for trading_amt_ma{5, 20, 60, 120, 252} columns, declared
# NUMERIC(24,4) — |value| < 10^(24-4) = 10^20 after rounding to 4 dp.
# Matches the source column precision (stats.{etf_liquidity_margin,
# index_basic_stats,stock_liquidity_margin}.trading_amount is NUMERIC(24,4))
# so broad-index daily turnover up to 10^20 yuan fits without overflow.
# Daily trading_amount for broad indices (e.g. SSE Composite) can reach
# 10^13+ yuan on busy days; NUMERIC(16,4) (cap 10^12) was found too tight
# and ~15% of index rows were overflow-nulled under that bound. Used by
# guards.null_if_overflow when max_abs is overridden per-column.
NUMERIC_WIDE_MAX_ABS = 10**20
