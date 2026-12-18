"""analysis.smallcap_rotation.config — module constants.

The output table, the study's metric knobs (windows / thresholds /
horizons), the output column contract, and the identity constants that
pin WHAT the series measures (never which codes the run covers — the
run has no code scope; it is ONE market-level series whose theme
membership resolves from the classification at run time). Pure
literals — nothing here imports pandas, so any module may import
config before the cudf.pandas hook installs. The metric definition and
the study it encodes live in the ``__main__.py`` docstring.
"""

from _common.lookback import MAX_LOOKBACK

# ---------------------------------------------------------------------------
#  Configuration
# ---------------------------------------------------------------------------

TABLE = "analysis.smallcap_rotation"
ANALYSIS_NAME = "smallcap_rotation"
ANALYSIS_DESCRIPTION = (
    "Daily large-cap-crowdedness vs 中小盘 rotation study series: the "
    "中小盘 strategy theme's equal-weight composite (the theme's active "
    "index members, resolved from stats.sec_classification at run time) "
    "measured against TWO comparators — the large-cap index 沪深300 and "
    "the broad-market index 上证指数 — daily returns, 20-row realized "
    "vols, the large-cap crowd gauge (crowdedness_score_ma5 of the "
    "沪深300 pool) with its trailing-1260-row percentile rank and the "
    ">= 0.80 crowd-event flag, and the forward cumulative theme-vs-"
    "comparator excess over the next 5 / 10 / 20 / 60 rows for each "
    "comparator. Study 2026-12-16: after large-cap crowd events the "
    "theme beats the LARGE-CAP index over the following weeks (fwd "
    "excess +0.25% / +0.42% / +0.53% / +0.97% at 5/10/20/60 rows "
    "trailing 5y, win 65-68% vs ~51% calm) with higher absolute "
    "fluctuation and a 10-20-row build lag. Study 2026-12-17 "
    "(user-directed \"should study small cap vs large cap, and small "
    "cap vs broadmarket index\"): the rotation is a SIZE rotation, not "
    "small-cap alpha over the whole market — vs the broad-market index "
    "the same events measure +0.09% / +0.07% / -0.11% / -0.78% (win "
    "23% at 60 rows) and the two daily excess series correlate only "
    "0.62, so both comparators are stored and rendered side by side. "
    "Serves the Market Crowdedness page's 中小盘 mode through "
    "/api/analysis/market-crowdedness/small-cap."
)

# The strategy theme whose INDEX members form the composite — a
# classification id (data-defined membership), never a stored code
# list: stats.sec_classification industry_id + is_industry_not_strategy
# = FALSE resolved at run time.
THEME_INDUSTRY_ID = "STRAT_MID_SMALL"  # 中小盘

# THE TWO COMPARATORS (2026-12-17, user-directed "should study small
# cap vs large cap, and small cap vs broadmarket index"):
#   large cap  — 沪深300: the large-cap index AND the crowd gauge pool,
#     deliberately the same (the pool whose crowding drives the
#     rotation is also the size baseline).
#   broad market — 上证指数: the whole-market index the size rotation
#     is distinguished from (the study: vs the whole market the
#     crowd-event excess inverts at long horizons — a size story, not
#     market alpha).
# METRIC PARAMETERS naming what the series measures (like the DDL
# banner says), not run scopes — the pipeline covers no code universe.
LARGE_CAP_CODE = "000300"      # 沪深300 — comparator #1 AND the gauge pool
BROADMARKET_CODE = "000001"    # 上证指数 — comparator #2 (the whole market)

# The composite comparators as (column-stem, code) pairs — the compute
# walks BOTH families of columns over this one table.
COMPARATORS: tuple[tuple[str, str], ...] = (
    ("large", LARGE_CAP_CODE),
    ("market", BROADMARKET_CODE),
)

# Fluctuation lens: the professional 20-day realized-vol convention,
# annualized by the TRADING_DAYS_PER_YEAR house constant.
VOL_WINDOW = 20
TRADING_DAYS_PER_YEAR = 252

# The crowd gauge's own-history percentile: the trailing window is the
# house 5y lookback cap (1260 pool-date rows), >= 60 obs to define.
PCT_WINDOW = MAX_LOOKBACK.rows
MIN_PCT_OBS = 60

# A large-cap crowd event = the gauge's percentile rank >= 0.80 — the
# rotation trigger measured in the 2026-12-16 study.
EVENT_PCT = 0.80

# Forward excess horizons (trading rows) — measured per comparator.
FWD_HORIZONS: tuple[int, ...] = (5, 10, 20, 60)

# Each comparator's OWN forward cumulative returns (the shock table's
# absolute leg) over these horizons.
FWD_OWN_HORIZONS: tuple[int, ...] = (5, 20)

# The spread-study metrics (2026-12-17, user-directed "study spread
# between two curve" + "the spread should be rolling days not
# aggregated"): rot20 — the trailing 20-row cumulated rel_ret (the
# rotation-strength metric) — and the comparator's forward cumulative
# returns, both per comparator.
ROT_WINDOW = 20

# THE SPREAD IS ROLLING (2026-12-17, user-directed "the spread should be
# rolling days not aggregated"): the gap between the theme curve and
# EACH comparator curve when BOTH are rebased to 100 at the start of
# the trailing SPREAD_WINDOW_ROWS window — trailing 120 rows (~6
# months, the relative-strength convention; measured 5y vs 沪深300:
# -9.1..+12.5, vs 上证指数: -7.2..+8.0, two-sided and responsive, vs
# the since-start aggregate that only drifts with the era). Well under
# the 5y lookback cap.
SPREAD_WINDOW_ROWS = 120

# The shock gauge of the crowd x shock study (2026-12-17, user-directed
# "study on large cap crowdedness and broadmarket significant rise or
# fall how small cap index would perform"): a comparator day is
# SIGNIFICANT when its return's z-score vs the trailing Z_WINDOW-row
# sigma (the professional 1-year convention, min 60 obs) breaches
# +/- SHOCK_Z. The z itself is stored per comparator (large_z /
# market_z); the threshold lives where the bucketing happens (the
# shock_crowd view) and is mirrored in the UI's tooltip. The matrix's
# conditioning z is the LARGE-CAP one (large_z — the crowd gauge pool's
# own index, where the measured crowd-conditioned story holds; on the
# broad-market z the crowd baseline inverts — the study's read, on the
# UI's tooltips).
Z_WINDOW = 250
SHOCK_Z = 2.0

# The trailing rows re-derived on every incremental run: the forward
# excess matures (a row's fwd_excess_*_60 fills only after 60 more
# rows) and the rolling vols / percentile rank drift with new bars.
# 70 rows covers the longest horizon with slack.
REFRESH_ROWS = 70

OUT_COLUMNS: list[str] = [
    "date",
    "theme_ret", "theme_vol_20", "theme_n",
    "large_ret", "rel_ret_large", "large_vol_20", "large_z",
    "market_ret", "rel_ret_market", "market_vol_20", "market_z",
    "crowd_large", "crowd_large_pct", "is_crowd_event",
    "fwd_excess_large_5", "fwd_excess_large_10",
    "fwd_excess_large_20", "fwd_excess_large_60",
    "fwd_excess_market_5", "fwd_excess_market_10",
    "fwd_excess_market_20", "fwd_excess_market_60",
    "spread_large", "spread_market",
    "rot20_large", "rot20_market",
    "fwd_large_5", "fwd_large_20", "fwd_market_5", "fwd_market_20",
    "theme_members",
]
OUT_FLOAT_COLUMNS: list[str] = [
    "theme_ret", "theme_vol_20",
    "large_ret", "rel_ret_large", "large_vol_20", "large_z",
    "market_ret", "rel_ret_market", "market_vol_20", "market_z",
    "crowd_large", "crowd_large_pct",
    "fwd_excess_large_5", "fwd_excess_large_10",
    "fwd_excess_large_20", "fwd_excess_large_60",
    "fwd_excess_market_5", "fwd_excess_market_10",
    "fwd_excess_market_20", "fwd_excess_market_60",
    "spread_large", "spread_market",
    "rot20_large", "rot20_market",
    "fwd_large_5", "fwd_large_20", "fwd_market_5", "fwd_market_20",
]
