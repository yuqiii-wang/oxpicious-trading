"""Pure constants for builds.market_regimes — no I/O, no pandas import.

Everything the market-REGIME state build needs to know about its
target table (stats.market_regimes), its detector parameters (the
2026-09 Phase-A study calibration, docs/market_regimes_study.md), and
its per-sec_type source tables lives here. REPLACES builds.market_hypes
(the boolean episode detector over stats.mov_ave_market_hypes —
dropped).
"""
from __future__ import annotations

import datetime

from _common.labels import REGIME_CODE

# ---------------------------------------------------------------------------
#  Target table
# ---------------------------------------------------------------------------

# stats.market_regimes (database/sql/stats/18_market_regimes.sql):
# one row per (sec_type, code, TRADING date) — the DAILY 4-state regime
# label. PK (code, sec_type, date), hash-partitioned by code.
TABLE = "stats.market_regimes"

# Derived shading table (same SQL file, written by this build): one row
# per CONTIGUOUS same-regime run of the daily registry — the UI's
# regime-shading source (the shared CodeTrendChart's Regimes toggle +
# the MA-Spread panel's regime chips, served by GET
# /api/analysis/market-regimes). Replaces the former per-query VIEW
# (gaps-and-islands recomputed on every request) with a pure row read.
SPANS_TABLE = "stats.market_regime_spans"

# Regime vocabulary (the taxonomy's exhaustive states, ordinal order).
# The regime column is SMALLINT (the static.label_dim contract): the build
# writes the label's ordinal IN THIS TUPLE, so its order must match the
# shared mapping's code order — fail fast on drift.
REGIMES: tuple[str, ...] = ("calm", "hot", "panic", "quiet")
# The shared mapping appends "all" (the POOLED pseudo-label — signal_curves
# vocabulary only, never a market_regimes row), so assert the hosted states
# as the mapping's PREFIX with matching codes: any reorder of the real four
# still fails fast here.
assert (
    tuple(REGIME_CODE)[: len(REGIMES)] == REGIMES
    and all(REGIME_CODE[r] == i for i, r in enumerate(REGIMES))
), (
    "builds.market_regimes.REGIMES order drifted from _common.labels.REGIME_CODE"
)

# ---- Detector parameters (Phase-A study calibration, recorded per row) ----
# All inputs TRAILING + SHIFTED 1 row (no look-ahead — the px_vol
# log_level convention; see compute.py for the derivation).
VOL_SPAN = 20              # EWMA span (trading rows) of ret_1d^2
VOL_MIN_PERIODS = 10
VOL_Z_WINDOW = 252         # trailing rows for the vol_z moments
VOL_Z_MIN_PERIODS = 60
AMT_Z_WINDOW = 252         # trailing rows for the amt_z moments
AMT_Z_MIN_PERIODS = 60

# Regime bars: vol_z > VOL_BAR separates elevated volatility (hot /
# panic); amt_z > AMT_BAR separates volume expansion (hot / quiet).
# (1.0, 1.0) is the study's chosen calibration — index day coverage
# calm 71% / hot 6% / panic 8% / quiet 15%; the (0.75, 0.75) variant
# was tested and rejected (weaker premise separation, worse acceptance).
VOL_BAR = 1.0
AMT_BAR = 1.0

# The calibration every state row records (the registry's parameter
# columns, in table order) — ONE source of truth for what
# compute.attach_build_parameters writes and what the incremental
# build's drift audit compares the stored rows against.
BUILD_PARAMETERS = {
    "vol_span": VOL_SPAN,
    "vol_min_periods": VOL_MIN_PERIODS,
    "vol_z_window": VOL_Z_WINDOW,
    "vol_z_min_periods": VOL_Z_MIN_PERIODS,
    "amt_z_window": AMT_Z_WINDOW,
    "amt_z_min_periods": AMT_Z_MIN_PERIODS,
    "vol_bar": VOL_BAR,
    "amt_bar": AMT_BAR,
}

# ---------------------------------------------------------------------------
#  Incremental (warm-start) build — the default run mode
# ---------------------------------------------------------------------------
# The detector is causal (trailing EWMA + trailing z windows, both
# shifted), so a code's rows are reproducible from a TAIL of its history:
# a recompute fed the last INC_WINDOW_DAYS calendar days writes rows
# bit-for-bit equal to the full-history recompute from the
# INC_HIST_ROWS-th row of the window on. Measured 2026-11-26 on all four
# sec_types (temp_scripts/study_regime_incremental_exactness.py): the
# EWMA vol leg settles to the last bit after 440 rows (the window start's
# (1-alpha)^440 residue drops below float64 resolution); vol_z then needs
# its full VOL_Z_WINDOW on top. Rows at position >= INC_HIST_ROWS in a
# windowed frame are therefore exact — 0.0 max diff on index / ETF /
# industry, one single-ulp (1.1e-16) row in 313K on stock — and the same
# study showed the full recompute reproduces every stored row exactly
# (the cuDF path is bit-stable run to run).
INC_EWMA_SETTLE_ROWS = 440
INC_HIST_ROWS = INC_EWMA_SETTLE_ROWS + VOL_Z_WINDOW   # 692
# ~835 trading rows: the INC_HIST_ROWS of warm-up plus a ~140-row audit
# band of STORED rows the drift audit re-derives every run (the horizon
# within which a source rewrite is detected).
INC_WINDOW_DAYS = 1250

# Drift audit tolerance per evidence column — stored vs recomputed on the
# audit rows. Far above the windowed recompute's noise (<= 1.2e-16) and
# far below the smallest real rewrite (a back-adjustment or source
# correction moves the evidence by >= 1e-8); regime labels and the
# parameter columns are compared exactly.
INC_DRIFT_ATOL = {"vol": 1e-12, "vol_z": 1e-9, "amt_z": 1e-9}
INC_DRIFT_RTOL = 1e-9

# Guards against a bad read wiping or churning the registry: an EMPTY
# active universe skips the sec_type untouched, and a stale-code set
# larger than BOTH this many codes AND this share of the registry is
# reported, not purged (the wholesale build's scope purge had no such
# failure mode — an empty universe simply wrote nothing). The absolute
# floor keeps one or two real delistings purgeable on a small universe.
INC_STALE_PURGE_MAX_SHARE = 0.10
INC_STALE_PURGE_MIN = 20

# A drift share above this is reported at WARNING: whole-universe drift
# means a global source rewrite or a calibration change (every drifted
# code is still rebuilt correctly — the run just costs a full rebuild).
INC_MASS_DRIFT_SHARE = 0.30

# The `lo` slot of a full-history source read (sql_views source_*).
FULL_HISTORY_FROM = datetime.date(1, 1, 1)

# All output column names of stats.market_regimes in the order they
# appear in the table (must stay in sync with the CREATE TABLE in
# 18_market_regimes.sql — COPY inserts with this explicit column order).
MARKET_REGIMES_COLUMNS = (
    "sec_type", "code", "date", "regime",
    "vol", "vol_z", "amt_z",
    "vol_span", "vol_min_periods",
    "vol_z_window", "vol_z_min_periods",
    "amt_z_window", "amt_z_min_periods",
    "vol_bar", "amt_bar",
)

# All output column names of stats.market_regime_spans in the order
# they appear in the table (must stay in sync with the CREATE TABLE in
# 18_market_regimes.sql — COPY inserts with this explicit column order).
MARKET_REGIME_SPANS_COLUMNS = (
    "sec_type", "code", "regime", "start_date", "end_date", "span_days",
)

MARKET_REGIMES_DESCRIPTION = (
    "Daily market-REGIME state registry: one row per (sec_type, code, "
    "trading date) classifying the day into ONE of four exhaustive "
    "regimes — hot (vol_z > vol_bar AND amt_z > amt_bar: elevated "
    "volatility WITH volume expansion — the retired boolean 'hyped'), "
    "panic (vol_z > vol_bar AND amt_z <= amt_bar: elevated volatility "
    "WITHOUT volume expansion — exhaustion/unwind, invisible to the old "
    "AND-gated hype boolean), quiet (vol_z <= vol_bar AND amt_z > "
    "amt_bar: volume expansion without price movement) or calm "
    "(everything else). vol_z = z of the code's EWMA realized "
    "return-volatility (sqrt(EWMA(ret_1d^2, span=20))) vs its own "
    "trailing 252-row moments, amt_z = z of log(trading_amount) vs its "
    "own trailing 252-row moments — BOTH legs shifted 1 row (no "
    "look-ahead; the px_vol log_level convention — unlike the retired "
    "stats.mov_ave_market_hypes centered ±10y look-ahead percentile "
    "base). Days without state yet (first 60 rows) carry regime='calm' "
    "with NULL evidence. The parameter columns record the build's "
    "calibration. Phase-A study: docs/market_regimes_study.md — the "
    "regime split carries materially different forward behavior "
    "(mov_rsi/mov_std reversal means 5-9x stronger in hot/panic than "
    "calm on the index universe). Built by builds.market_regimes — "
    "INCREMENTAL by default: each code is recomputed from a warm-start "
    "window of its own history and only its missing rows are written; "
    "the stored rows are audited against the recompute every run, and a "
    "code whose rows no longer reproduce (ETF adj_close "
    "back-adjustments, source corrections, a calibration change) is "
    "rebuilt whole from its full history (margin_changes precedent); "
    "--force keeps the wholesale scope rebuild. Derived shading table: "
    "stats.market_regime_spans (advanced with the states, materialized "
    "by this build). "
    "The sec_type column stores its static.label_dim ('sec_type' domain) "
    "SMALLINT code (0 etf / 1 index / 2 stock / 3 industry — the "
    "label-code contract; this build's scopes are etf/index/stock/"
    "industry). 'industry' rows classify the composite industry series "
    "(stats.industry_basic_stats pool_size = 3 'all' slice: mean_close "
    "+ total_trading_amount) keyed as code = industry_id — the regime "
    "labels behind the Margin Trends industry attribution's "
    "hyped-vs-drained regime split."
)

# ---------------------------------------------------------------------------
#  Source tables (stats schema)
# ---------------------------------------------------------------------------

SEC_TYPES = ("etf", "index", "stock", "industry")

# Identity table per sec_type — the active-universe pre-filter
# (fetch_codes_with_recent_data_async). Same convention as the retired
# market_hypes build. Industry reads the stats.industry_identity VIEW
# (the (date, code, name) reshape of the pool-'all' + aggregation_src-
# 'all' composite slice — the sibling analysis builds' identity table;
# the view's internal pins keep the universe one row per (date,
# industry) now that industry_basic_stats also carries per-source
# margin rows), pre-filtered on code recency.
SEC_TYPE_IDENTITY_TABLE = {
    "etf":   "stats.etf_identity",
    "index": "stats.index_identity",
    "stock": "stats.stock_identity",
    "industry": "stats.industry_identity",
}

# The code column of each identity table.
SEC_TYPE_IDENTITY_CODE_COLUMN = {
    "etf": "code",
    "index": "code",
    "stock": "code",
    "industry": "code",
}

# Per-sec_type source READS: code, date (epoch float — the fetch.py
# convention), price and trading_amount — one sql_views template per
# sec_type (database/sql_views/builds/market_regimes/fetch/
# source_<sec_type>.sql, rendered by fetch.py through
# _common.sql_views.render_sql_view with a `codes` array slot and a `lo`
# date-floor slot: FULL_HISTORY_FROM for a whole-history read, the
# warm-start window's floor for an incremental one). The regime legs need
# NOTHING else (no std columns — the vol leg is computed from returns).
# Same JOIN structure / price semantics as the forecast engines'
# fetch_analysis_inputs (etf uses adjustment-adjusted close; index /
# stock close from basic_stats; close-less rows excluded — a NULL close
# would zero ret_1d and poison the vol leg).
#
# industry: the composite industry series (stats.industry_basic_stats,
# pool_size = 3 'all' slice — the SAME series the Margin Trends page
# plots and reads close/trading_amount from). price = mean_close (the
# equal-weighted member-mean composite — a membership change can bump
# the vol leg for a few days; accepted, it is the only industry price
# series and the regime is a coarse 4-state label).
SEC_TYPE_SOURCE_VIEW = {
    "etf": "builds/market_regimes/fetch/source_etf",
    "index": "builds/market_regimes/fetch/source_index",
    "stock": "builds/market_regimes/fetch/source_stock",
    "industry": "builds/market_regimes/fetch/source_industry",
}
