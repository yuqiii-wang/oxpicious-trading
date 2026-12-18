"""Configuration for analysis.analysis_composites (composite analyses)."""
from __future__ import annotations

from _common.labels import POOL_SIZE_CODE

# ---------------------------------------------------------------------------
#  Table / identity
# ---------------------------------------------------------------------------

TABLE_OFFSETS = "analysis_composites.industry_corr_benchmark_offsets"

ANALYSIS_NAME_OFFSETS = "industry_corr_benchmark_offsets"

# Mirrors the identity description in
# database/sql/analysis/analysis_composites/01_industry_corr_benchmark_offsets.sql.
ANALYSIS_DESCRIPTION_OFFSETS = (
    "Opposite industry correlations by benchmark offset: pairwise Pearson "
    "correlation of two industries' MA curves of mean_close "
    "(stats.industry_basic_stats) audited over 20/60/252 trading-day "
    "windows, RAW (overall_corr_ma{W}_{W}d) and after the common "
    "benchmark move is removed (offset_sub_corr_*): the offset curves are "
    "the CONSOLIDATED stats.cross_stats primitive "
    "code_price_with_benchmark_offset — per member index the daily "
    "close-change minus the benchmark's daily change — averaged over the "
    "industry's member indices per pool bucket (builds.industry "
    "classification: <51 small, <=180 mid, else large; compositionless "
    "members contribute to 'all' only) and cumulated from the window "
    "start (Pearson removes the per-window constant, so this equals the "
    "correlation of the offset levels). Derived "
    "opposite_score_ma{W}_{W}d = (1 - offset_sub_corr)/2 in [0,1] "
    "(1 = perfectly opposite once the benchmark factor is removed). One "
    "row per (industry_id, benchmark_industry_id, pool_size, "
    "benchmark_code, start_date, interval); window grid identical to "
    "analysis.industry_correlations (frozen stride-20 starts) PLUS one "
    "TRAILING window per W ending at the latest calendar date — "
    "recomputed on every run and carrying only its own W's metrics, so "
    "the audit always has a live point at the data frontier (superseded "
    "trailing rows are deleted). Default benchmark 000300. "
    "Sources: stats.industry_basic_stats.mean_close + "
    "stats.cross_stats.code_price_with_benchmark_offset (built by "
    "builds.cross_stats). Built by python -m analysis.analysis_composites "
    "(incremental / --force / --industry filtered)."
)

# ---------------------------------------------------------------------------
#  Window grid — identical to analysis.industry_correlations
# ---------------------------------------------------------------------------

# Same-pool slices materialized (cross-pool comparisons intentionally not
# materialized — see analysis/market_beta/correlations.py). Pool
# values are static.label_dim SMALLINT codes: industry_basic_stats.pool_size
# stores codes (0 small / 1 mid / 2 large / 3 all), so the frame filter
# must compare against codes, never label strings.
POOL_SIZES = [POOL_SIZE_CODE[p] for p in ("small", "mid", "large", "all")]

# Window lengths in trading days: *_ma{W}_{W}d audits the W-day window
# starting on start_date over the W-day MA curves.
WINDOWS = [20, 60, 252]

# Stride in trading days between consecutive window starts on the pool
# calendar grid (stored as the `interval` column, default 20).
INTERVAL_DAYS = 20

# Minimum overlapping dates for a (pair, pool) to be materialized at all.
MIN_OVERLAP = min(WINDOWS)

# Re-emit grace (trading days) for recently COMPLETED stride windows: a
# stride start whose window END is within this many trading days of the
# calendar frontier is re-targeted on every run — like the trailing
# window, not frozen. Late-landing source rows (cross-border indices
# whose CSI close rows arrive a day+ behind) make additional pairs valid
# only AFTER the stride start is already table-grain covered, so the
# frozen coverage check alone never re-emits those pairs (2026-10-17
# study: the stride window ending 2026-10-16 carried only C(72,2) of
# C(106,2) pairs). Cost: at most one stride start per W inside the grace
# window — roughly doubling the daily trailing-refresh upsert volume.
RECENT_STRIDE_GRACE_DAYS = 10

# ---------------------------------------------------------------------------
#  Sources
# ---------------------------------------------------------------------------

# Industry composite close (trend source — same as correlations step).
BASELINE_TABLE = "stats.industry_basic_stats"

# Benchmark index closes (offset source).
BENCHMARK_TABLE = "stats.index_basic_stats"

# Broad-market offset benchmarks materialized by default. benchmark_code is
# part of the PK, so additional benchmarks can coexist (--benchmark).
DEFAULT_BENCHMARKS = ("000300",)

# ---------------------------------------------------------------------------
#  Rise/Fall Asymmetry (--rf-only; 2026-12-18 study
#  temp_scripts/study_rise_fall_asymmetry_2026-12-18.py) — how fast a
#  security rises vs falls, and how many relief rallies the falls carry.
# ---------------------------------------------------------------------------

TABLE_RF_LEGS = "analysis_composites.rise_fall_legs"
TABLE_RF_RELIEFS = "analysis_composites.rise_fall_reliefs"
TABLE_RF_DAILY = "analysis_composites.rise_fall_daily"

ANALYSIS_NAME_RF = "rise_fall_asymmetry"

# Mirrors the identity description in
# database/sql/analysis/analysis_composites/rise_fall_legs.sql.
ANALYSIS_DESCRIPTION_RF = (
    "Rise/Fall Asymmetry: how fast a security RISES vs how fast it "
    "FALLS, and to what extent each direction reaches toward the "
    "lows/highs — measured per the 2026-12-18 speed/extent study, no "
    "trading signals. The close path is segmented into alternating "
    "zigzag legs (pivot confirmed on a >=5% close reversal; ETF "
    "adjusted close, index/stock raw); each leg carries SPEED "
    "(bp/trading-day, Kaufman-style path efficiency, sigma-unit "
    "amplitude, time-to-extreme of the adverse extreme) and EXTENT "
    "(the pivot's position inside the trailing 120-row close range, "
    ">=2% relief moves with count/sizes/first-half share/retracement "
    "fraction, max adverse excursion) — analysis_composites."
    "rise_fall_legs + rise_fall_reliefs. Per day, trailing-252-row "
    "gauges over the legs completed in-window beside the close-range "
    "dwell/freshness reads (analysis_composites.rise_fall_daily): "
    "speed_ratio (median rise / |fall| leg speed), dur_ratio, er_ratio "
    "(direction-split path efficiency), sigma_speed_ratio, "
    "tte_rise/tte_fall (front-loading), amp_ratio, sigma_extent_ratio, "
    "pivot_pos_rise/pivot_pos_fall, dwell near the 60d/252d range "
    "extremes, days-since the 60d close high/low, recovery/retrace "
    "ratios, relief_rate / retracement_frac / relief_early_share, each "
    "headline with its own trailing-1260-row history percentile and "
    "the write-time speed_state / relief_state classifications. Built "
    "by python -m analysis.analysis_composites --rf-only."
)

# sec_types the rise/fall analysis computes (--sec-type). Industry and
# macro series are composite/rebased curves — excluded (a rebased index
# has no meaningful leg asymmetry).
RF_SEC_TYPES = ("index", "etf", "stock")

# Zigzag reversal threshold: a leg's pivot is confirmed once the close
# reverses >= REVERSAL_PCT off the running extreme. The 2026-12-18 study
# measured theta = 5% as the discriminator (3% legs fragment; 5% matches
# the multi-week swing the card audits).
REVERSAL_PCT = 0.05

# Relief-move threshold inside a leg (fall: rebound rallies; rise:
# pullbacks). The study's measured definition: >=2%, each closed by a
# later new leg extreme (the trailing unclosed relief belongs to the
# NEXT leg).
RELIEF_PCT = 0.02

# A security needs at least this many rows for any legs/gauges.
RF_MIN_ROWS = 120

# The daily gauge's trailing window (trading rows) — anchored at each
# row's own date.
GAUGE_WINDOW_ROWS = 252

# Minimum daily rows in the gauge window for the gauge columns to be
# non-NULL.
GAUGE_MIN_ROWS = 120

# Own-history percentile window for the headline gauge ranks (the 5y
# MAX_LOOKBACK.rows cap — _common.lookback).
GAUGE_RANK_WINDOW_ROWS = 1260

# The leg-window gauges need at least this many legs PER SIDE in the
# window (a median of one value is not a median).
MIN_LEGS_PER_SIDE = 2

# rf_speed_state thresholds on speed_ratio (labels 'rf_speed_state':
# fall_fast < 1-FAST_BAND <= balanced < 1+FAST_BAND <= rise_fast).
SPEED_FAST_BAND = 0.15

# rf_relief_state thresholds on retracement_frac (labels
# 'rf_relief_state': one_way < RELIEF_ONE_WAY <= mild_relief <
# RELIEF_CHOPPY <= choppy).
RELIEF_ONE_WAY = 0.10
RELIEF_CHOPPY = 0.30

# --- the 2026-12-18 speed/extent study's constants ------------------------

# The close range behind each leg's pivot_pos (trading rows ending at
# the pivot; close-based — mov_ave_high_low carries the intraday
# variants).
PIVOT_POS_WINDOW = 120

# The sigma behind each leg's sigma_ext: trailing-252-row std of daily
# close returns at the pivot (local, time-varying — the study's rule
# that pooled sigma mislabels legs under reverse-leverage regimes);
# NULL under SIGMA_MIN_RETURNS.
SIGMA_WINDOW = 252
SIGMA_MIN_RETURNS = 60

# The dwell / freshness close-range windows (the daily reads).
DWELL_WINDOWS = (60, 252)
DWELL_TOP_FRAC = 0.80     # range_pos > this counts as near the high
DWELL_BOT_FRAC = 0.20     # range_pos < this counts as near the low
