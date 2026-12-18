"""Config for analysis.debt_analytics — the debt / rates analytics behind
the Analysis app's "Debt" tab (/analysis/debt). One frozen config: every
window, tenor set and verified schedule the pipeline uses lives here."""
from __future__ import annotations

from dataclasses import dataclass

from _common.lookback import MAX_LOOKBACK
from _common.labels import (
    BOND_TENOR_CODE,
    BOND_TENOR_MEAN_CODES,
    CREDIT_CURVE_CODE,
    SEC_TYPE_CODE,
)

# --- output tables (database/sql/analysis/debt_*.sql) --------------------
EQUITY_PREMIUM_TABLE = "analysis.debt_equity_premium"
STOCK_BOND_SEESAW_TABLE = "analysis.debt_stock_bond_seesaw"
CURVE_PCA_TABLE = "analysis.debt_curve_pca"
CARRY_TABLE = "analysis.debt_carry"
NCD_POLICY_SPREAD_TABLE = "analysis.debt_ncd_policy_spread"
CN_US_SPREAD_TABLE = "analysis.debt_cn_us_spread"
YIELD_STREAKS_TABLE = "analysis.debt_yield_streaks"
DEBT_ROOF_FLOOR_LINES_TABLE = "analysis.debt_roof_floor_lines"
DEBT_ROOF_FLOOR_ESTIMATES_TABLE = "analysis.debt_roof_floor_estimates"
DEBT_RSI_RANKS_TABLE = "analysis.debt_rsi_ranks"
POLICY_BOUND_TABLE = "analysis.debt_policy_bound"
SEESAW_SIGNAL_TABLE = "analysis.debt_seesaw_signal"

# The two per-index tables' RUN SCOPE is never a constant here: it is the
# passed --codes argument (_common.code_scope.CodeScope — no --codes =
# every index code, the nightly / dev scope since 2026-11-29; --codes
# test = the named test scope; --code = the pages' on-demand one-index
# build).

# The bond-curve tenors the curve PCA and the carry table share: each
# stats.debt_treasury column with its maturity in years, ascending. The
# sub-1Y money-market tenors and the 40Y / 50Y ultra-longs stay out —
# the analytics describe the bond curve.
CURVE_TENORS: tuple[tuple[str, float], ...] = (
    ("cb_1y", 1.0), ("cb_2y", 2.0), ("cb_3y", 3.0), ("cb_5y", 5.0),
    ("cb_7y", 7.0), ("cb_10y", 10.0), ("cb_15y", 15.0), ("cb_20y", 20.0),
    ("cb_30y", 30.0),
)

# Composite tenor-mean columns on stats.debt_treasury (and matching
# bond_tenor label codes on stats.debt_credit_curve): all (0d..50y),
# short (<= 1y), long (> 1y). Kept outside CURVE_TENORS because Curve PCA
# and Carry require the 9 individual numeric maturities above.
MEAN_TENOR_COLS: tuple[str, ...] = ("cb_all", "cb_short", "cb_long")
MEAN_TENOR_CODES: tuple[int, ...] = BOND_TENOR_MEAN_CODES

# The single-rate MLF tenders the PBoC's OMO transaction bulletins
# stopped carrying after 2024-08 — verified against the PBoC's monthly
# "中期借贷便利开展情况" pages: 2024-09-25 cut the rate to 2.00% and the
# five following tenders priced at the same 2.00%. 2025-02-25 is the
# LAST single-rate MLF operation — from 2025-03-25 the MLF is a
# fixed-quantity, multiple-price (美式) tender with no single rate, so
# the MLF leg of the funding gauge ends there by design.
MLF_TENDER_SCHEDULE: tuple[tuple[str, float], ...] = (
    ("2024-09-25", 2.00), ("2024-10-25", 2.00), ("2024-11-25", 2.00),
    ("2024-12-25", 2.00), ("2025-01-24", 2.00), ("2025-02-25", 2.00),
)

# The stock-bond see-saw (股债跷跷板): the CGB tenors the index return is
# correlated against — the policy-anchored 1Y end, the 10Y headline, the
# 30Y long end and 5Y between (a subset of CURVE_TENORS), and the rolling
# windows in rows (the 2026-11-29 study's 60-session headline plus a
# one-month and a half-year reading).
SEESAW_TENORS: tuple[str, ...] = ("cb_1y", "cb_5y", "cb_10y", "cb_30y")
SEESAW_WINDOWS: tuple[int, ...] = (20, 60, 120)

# The yield streaks (收益率破区间区间段) — the band-break episode grid,
# the PE card's (analysis.pe_pct_streaks) combo set: the trailing
# windows in published observations (~1 / 2 / 3 / 5 interbank years)
# and the band tightness pct ([pct, 100-pct] percentiles).
YIELD_STREAKS_PERIODS: tuple[int, ...] = (252, 504, 756, 1260)
YIELD_STREAKS_PCTS: tuple[int, ...] = (1, 5, 10)

# The SHORT-TERM SIGNAL RULE (短期高低位's rule — the trailing-range
# position + the recent-high determination) — its range window and the
# fresh-extreme lookback: the trailing-range window (~1 interbank year;
# the range_pos_252 / dist_*_252_bp column names' 252) and the Wilder
# RSI windows on the yield (30 primary / 25 secondary — the hedge_pairs
# debt rules' HP_DEBT_RSI_WINDOWS, not the equity grid; 6 added
# 2026-12-02, user-directed "rsi 6 should also be present" in the
# Short-Term Movements substrate — the overlay's third window and the
# lattice the debt signal reads). 60 + 90 added 2026-12-16 (user-directed
# "study ma spread stats audit such as rsi and trend etc … re-adjust the
# time … for debt is less volatile": the debt-window study
# temp_scripts/debt_stm_stats_study_2026-12-16.py — on credit >=1Y the
# recent-high entries at RSI(60)/RSI(90) measure +13.3/+15.6 bp above the
# ~5.3 bp carry baseline (hit 73-75%, t 17.7/20.3, 6/7 positive years)
# vs the shipped 30's +9.3 and the equity grid 6-20's +7.6-8.4 — the
# LONG windows carry the debt edge; 30/25/6 stay first (the hedge_pairs
# debt rules read those column names). The RSI TAILS are the rank-bar
# percentiles the lattice stores both sides of (mirrors the hedge_pairs
# debt rules' HP_DEBT_RSI_TAILS — keep the two in step); the same study
# reads tail 5% as the debt-optimal cut (hit 72.8-77.3% vs 65-69% at 1%).
CURVE_RULE_RANGE_WINDOW: int = 252
CURVE_RULE_RSI_WINDOWS: tuple[int, ...] = (30, 25, 6, 60, 90)
CURVE_RULE_RSI_TAILS: tuple[int, ...] = (2, 5)

# The MA TREND block of the rule substrate (2026-12-16, the same
# user-directed study): the yield's SMA at the DEBT-SIZED windows
# 20/60/120 — the study's alignment chains compare the equity chain
# (y>ma5>ma20>ma60) against the debt chain (y>ma20>ma60>ma120) and the
# debt chain wins on every read (full-stack BREAK on credit >=1Y: +24.1 bp
# blend hit 86.3% t 27.7 7/7 positive years at ~2.0 flips/series/yr, vs
# the equity chain's +12.8; occupancy a cleaner 8-9.5% vs 12%) — "for
# debt ma20 can be more useful than ma5 for debt is less volatile". The
# plain yield-vs-SMA trend STATE never beats buy&hold on the CGB legs
# (0/9 series at every window) — the state columns are context; the
# measured timing stat is the FULL-STACK edge (ma_stack_ent / exit and
# the score-0 bear mirror). The windows are the equity MA-Spread
# MA_WINDOWS (5, 20, 60, 120, 252) minus the twitchy 5 (ma5 crosses
# ~6.3x/series/yr on CGB — whipsaw) and the redundant 252.
CURVE_RULE_MA_WINDOWS: tuple[int, ...] = (20, 60, 120)

# The roof/floor trendlines + level estimates (压力支撑趋势线) — the
# MA-Spread roof/floor stack ported to the yield series: the anchor-line
# windows in published sessions (the mov_ave_spread ESTIMATE_WINDOWS set
# — the 20d is not a roof/floor window: its top + 2nd anchors nearly
# coincide, degenerating the lines). The step owns the SERIES registry
# (build_yield_observation_frame — the yield-streaks registry: the
# treasury curve + the 12 credit curves); the METHOD registry is the
# SHARED static.label_dim 'roof_floor_method' vocabulary — no codes
# here, the kernel's ESTIMATE_METHOD_CODE map owns it (trendline 0 /
# donchian 1 / quantile 2 / channel 3 / boll 4 / median 5). The lines
# table also carries the SHORT-TERM SIGNAL RULE columns (see
# CURVE_RULE_* below).
ROOF_FLOOR_WINDOWS: tuple[int, ...] = (60, 120, 252, 504, 756, 1260)

# The POLICY-BOUND signal (政策利率边界, 2026-12-06, user-directed: study
# NCD vs policy rates after the MLF retirement and set the bounds up as
# Short-Term Movs rules; 2026-12-06 "update py logic and sql, ui should do
# little computation" — the band/rank/stance moved from the served UI's
# client-side evaluator INTO this pipeline; REFACTORED 2026-12-13 onto the
# density study temp_scripts/debt_policy_bound_density_study_2026-12-13.py
# after the shipped Touch machine measured 0.25-0.45 events/series/yr and
# its stance alternation put 1.5 years between events). The band is the
# yield's SPREAD TO THE POLICY LABEL rate (yield − P, bp): P = the 7D OMO
# reverse-repo policy-rate step (the 7D leg through 2026-10-30, then the
# OVERNIGHT reverse repo 1.25% from 2026-11-02, 公告[2026]第13号; the
# single-rate MLF record ended 2025-02-25). The bound lines are P +
# q05/q95 of the PRIOR window's spreads (point-in-time); the rank is the
# spread's percentile inside the trailing window. THE MACHINE (measured
# 2026-12-13): the episode-first HYSTERESIS — BUY entering the top zone
# (rank >= ENTRY_RANK, one signal per episode with K-day memory), SELL
# exiting when the rank falls back to EXIT_RANK (the hysteresis gap kills
# the whipsaw), the entry graded DEEP when it opens at >= DEEP_RANK (the
# measured dy60 −27bp / marker-pct 86 tier), plus the deep-test context
# marker while held. Credit SP +4.09% (IS +4.00/OOS +4.54, 4/5y, placebo
# +0.16) vs the shipped Touch +3.14%; NCD 1.46 ev/y (was 0.42); MM-short
# credit 1.41 ev/y 5/5y positive years. TREASURY LEGS FIRE NO EVENTS: the
# CGB machines measured placebo-grade in EVERY grid cell (the CGB spread
# to a 7-day policy rate is a duration premium, not a bound) — the
# treasury rows carry the band/rank context only. The constants ARE the
# shipped UI's (data_viz curveSignalOption.ts mirrors them; keep the two
# in step).
POLICY_BOUND_WINDOW: int = 504          # trailing sessions (~2 years)
POLICY_BOUND_MIN_OBS: int = 404         # 80% of the window before a rank/band exists
POLICY_BOUND_TOP_ZONE: float = 0.85     # the top zone (the context peak gauge + the entry)
POLICY_BOUND_FLOOR_ZONE: float = 0.15   # the floor zone (the context trough gauge)
POLICY_BOUND_ENTRY_RANK: float = 0.85   # the BUY entry (rank >= this, episode-first)
POLICY_BOUND_EXIT_RANK: float = 0.60    # the hysteresis SELL exit (rank <= this while held)
POLICY_BOUND_DEEP_RANK: float = 0.95    # the deep entry tier + the deep-test marker
POLICY_BOUND_EPISODE_K: int = 5         # the equity families' episode memory (rows)
POLICY_BOUND_TOP_EXTREME: float = 0.95  # (the deep rank; kept for the UI mirror)
POLICY_BOUND_FLOOR_EXTREME: float = 0.05
POLICY_BOUND_WARMUP_ROWS: int = 120     # stance starts here (the roof/floor rule's warm-up)

# The STOCK-BOND SEE-SAW signal (股债跷跷板, 2026-12-07, user-directed:
# "study Stock-Bond See-Saw and implement it to analysis signal short
# term tech to debt and reversely non-debt as new signal rules" — the
# EQUITY side is the analysis_signals `seesaw` family, this step is the
# DEBT side; REFACTORED 2026-12-13 onto
# temp_scripts/debt_seesaw_density_study_2026-12-13.py after the shipped
# pair measured ~1.1 events/series/yr with the BUY structurally
# once-per-cycle). The rule set (all measured, bond r_tot blend over the
# 221 ChinaBond series x the 000300 driver, strict T+1):
#   BUY  high_turn (regular) — the yield back inside its point-in-time
#        trailing-year band (the prior-252 10/90 pct, shifted) after >=
#        3 rows above it (+0.134%/event t+19.8 hit 91.3%, 0.73 ev/y —
#        2.4x the shipped 0.30); high_turn_deep GRADES the same day when
#        the ended streak was >= 5 rows above the 5/95 band (+0.177%
#        hit 93.6% — the shipped rule's population as a subset);
#        high_turn_120 — the same turn on the trailing-120 quarter band
#        (+0.130% t+24.4, 1.53 ev/y, every year 2020-26 positive).
#   SELL blowoff_floor — the DRIVER's equity blow-off (its Wilder RSI
#        past its own shifted trailing top-tail bar) episode-first
#        (SELL_EPISODE_K = 5 memory — per-event −0.171% t−9.2 vs the
#        K=1 restarts' −0.058) while the yield sits in its bottom-third
#        trailing-year zone AND the see-saw gate is on (c120 > 0.05 —
#        every tier measures stronger with it, the 2026-12-07 round-2
#        placebo reproduced); blowoff_floor_deep GRADES the same
#        condition at the deep floor (dlo <= +10bp, −0.086% t−5.5).
#   HONEST NEGATIVES (measured, not shipped): the driver SURGE tier
#   (20-row return >= 2σ x floor) is a 2026 loser (+0.128%/event — the
#   bond rallies after); the c120 > +0.3 股债双牛 guard adds nothing on
#   the composed stance (+1.98 vs +2.01); the flight-to-quality bond
#   BUY stays rejected (the 2026-12-07 study).
SEESAW_SIGNAL_DRIVER_CODE: str = "000300"  # the broad-market flagship (the see-saw card's equity leg)
SEESAW_SIGNAL_GAUGE_WINDOWS: tuple[int, ...] = (60, 120)
SEESAW_SIGNAL_MIN_PAIRS: int = 30          # a rolling gauge needs this many pairs (half the 60 window)
SEESAW_SIGNAL_LEVEL_WINDOW: int = 252      # "the year": the trailing range / band window
SEESAW_SIGNAL_FLOOR_POS: float = 1.0 / 3.0 # the bottom-third zone (the SELL gate)
SEESAW_SIGNAL_BAND_PCT: float = 10.0       # the REGULAR band percentiles (the 10/90 band)
SEESAW_SIGNAL_HIGH_STREAK_RUN: int = 3     # rows above the regular band before the turn counts
SEESAW_SIGNAL_DEEP_BAND_PCT: float = 5.0   # the deep grade's band (the 5/95 band)
SEESAW_SIGNAL_DEEP_HIGH_STREAK_RUN: int = 5  # rows above the deep band for the grade
SEESAW_SIGNAL_QUARTER_WINDOW: int = 120    # the quarter-band turn's window
SEESAW_SIGNAL_QUARTER_BAND_PCT: float = 5.0  # its band percentiles
SEESAW_SIGNAL_SELL_EPISODE_K: int = 5      # the SELL joint condition's episode memory
SEESAW_SIGNAL_SEESAW_GATE: float = 0.05    # the SELL's see-saw corr gate (c120 > this)
SEESAW_SIGNAL_DEEP_FLOOR_DLO_BP: float = 10.0  # the deep floor grade (dlo <= this)
SEESAW_SIGNAL_RSI_WINDOW: int = 10         # the driver's blow-off RSI (the study's w10)
SEESAW_SIGNAL_BLOWOFF_TAIL_PCT: float = 2.0  # its top-tail bar (the study's t2)
SEESAW_SIGNAL_BAR_WINDOW: int = MAX_LOOKBACK.rows       # the mov_rsi bar convention: trailing 5y (2026-12-15 cap, was 2520)
SEESAW_SIGNAL_BAR_MIN_PERIODS: int = 252


@dataclass(frozen=True)
class DebtAnalyticsConfig:
    """Every knob of the four steps (the defaults ARE the shipped
    definitions documented in the tables' DDL)."""

    # --- equity premium -------------------------------------------------
    sec_type_index: int = SEC_TYPE_CODE["index"]
    erp_benchmark: str = "cb_10y"   # the risk-free leg
    erp_window: int = 756           # 3 x 252 trading days
    erp_min_obs: int = 250          # obs before the channel / rank exists
    erp_pct_rank_window: int = MAX_LOOKBACK.rows
    # the rank's trailing window — the 5y lookback cap (2026-12-15; the
    # rank was EXPANDING over the index's whole history before)

    # --- stock-bond see-saw ---------------------------------------------
    seesaw_tenors: tuple[str, ...] = SEESAW_TENORS
    seesaw_headline: str = "cb_10y"  # a row exists only where it publishes
    seesaw_windows: tuple[int, ...] = SEESAW_WINDOWS
    # a rolling window needs half its pairs; the expanding corr this many
    # pairs; a calendar year's YTD corr this many
    seesaw_cap_window: int = MAX_LOOKBACK.rows
    # the trailing corr window at the lookback cap (2026-12-15; the
    # cumulative corr was EXPANDING since the index's first row,
    # >= 120 pairs, before); needs half the window's pairs
    seesaw_min_ytd: int = 20

    # --- curve PCA + carry share the tenor set --------------------------
    curve_tenors: tuple[tuple[str, float], ...] = CURVE_TENORS
    pca_window: int = MAX_LOOKBACK.rows
    # the trailing change window of the fit — the 5y lookback cap
    # (2026-12-15; the covariance was EXPANDING from the curve's first
    # date before)
    pca_min_changes: int = 120      # changes before the fit starts
    curvature_belly: str = "cb_2y"  # the butterfly the curvature score is restated on

    # --- NCD vs policy rates --------------------------------------------
    ncd_curves: tuple[tuple[str, int], ...] = (
        ("ncd_aaa", CREDIT_CURVE_CODE["ncd_aaa"]),
        ("ncd_aa_plus", CREDIT_CURVE_CODE["ncd_aa_plus"]),
        ("ncd_aa", CREDIT_CURVE_CODE["ncd_aa"]),
    )
    ncd_tenor: int = BOND_TENOR_CODE["1y"]
    tender_carry_days: int = 62     # monthly cadence + grace; then a rate is unknown
    mlf_tender_schedule: tuple[tuple[str, float], ...] = MLF_TENDER_SCHEDULE

    # --- CN-US spread (中美利差) -----------------------------------------
    # (curve column, us column, output suffix) — the matched tenors; the
    # US leg rides stats.us_treasury's par yields (the US banking-day
    # calendar), the CGB leg stats.debt_treasury's.
    cn_us_tenors: tuple[tuple[str, str, str], ...] = (
        ("cb_2y", "us_2y", "2y"),
        ("cb_5y", "us_5y", "5y"),
        ("cb_10y", "us_10y", "10y"),
        ("cb_30y", "us_30y", "30y"),
    )

    # --- yield streaks (band-break high/low episodes) --------------------
    # The treasury series (curve key + the cb_<tenor> columns) and the
    # CREDIT curves' standard tenors ('bond_tenor' codes 1y / 3y / 5y /
    # 10y — NCD publishes 1y only, and a curve without a tenor simply
    # produces no series).
    yield_streaks_curve: str = "cgb"
    yield_streaks_tenors: tuple[str, ...] = (
        "cb_1y", "cb_5y", "cb_10y", "cb_30y", *MEAN_TENOR_COLS,
    )
    yield_streaks_credit_tenor_codes: tuple[int, ...] = (
        BOND_TENOR_CODE["1y"], BOND_TENOR_CODE["3y"],
        BOND_TENOR_CODE["5y"], BOND_TENOR_CODE["10y"],
        *MEAN_TENOR_CODES,
    )
    yield_streaks_periods: tuple[int, ...] = YIELD_STREAKS_PERIODS
    yield_streaks_pcts: tuple[int, ...] = YIELD_STREAKS_PCTS
    yield_streaks_min_periods: int = 252
    # In-band re-entries of up to this many consecutive published
    # observations are bridged into the running streak (the PE card's
    # tolerance).
    yield_streaks_gap_tolerance: int = 5

    # --- roof/floor trendlines + level estimates -------------------------
    # The series registry (build_yield_observation_frame): EVERY published
    # tenor — the treasury curve reads all its bond tenors (the
    # curve-PCA/carry column set below) and the credit curves arrive
    # UNFILTERED (the fetch keeps every (curve, tenor) pair
    # stats.debt_credit_curve publishes; NCD's 6m/9m included). 2026-12-01
    # (user-directed): the UI's tenor pick moved INTO the classification
    # nav as the next-level filter, so the registry must offer each
    # curve's whole published tenor ladder — derived from the sources,
    # never a pinned list. Every anchor / estimate is a YIELD level (no
    # intraday range: the kernel's high = low = price).
    roof_floor_curve: str = "cgb"
    roof_floor_tenors: tuple[str, ...] = (
        tuple(col for col, _ in CURVE_TENORS) + MEAN_TENOR_COLS
    )
    roof_floor_windows: tuple[int, ...] = ROOF_FLOOR_WINDOWS

    # --- the SHORT-TERM SIGNAL RULE riding the roof/floor lines table ---
    # The 短期高低位 rule substrate (2026-12-01: the former stand-alone
    # analysis.debt_short_term_movements table folded into the roof/floor
    # lines rows — the roof/floor stack covers the yield + its trailing
    # envelope, so the rule columns ride there): the trailing-range
    # window (range_pos_252 / dist_*_252_bp) and the recent-high
    # determination (2026-11-30, user-directed "if debt yield is recently
    # high should buy, otherwise sell"; the studied winner,
    # temp_scripts/hp_debt_recent_state_study_2026-11-30.py: Wilder RSI
    # ON THE YIELD LEVEL ranked in its own shifted trailing-row history —
    # high yield-RSI = the yield stretched high = the bond at its
    # year-LOW price, the BUY polarity). The RSI WINDOWS are the
    # hedge_pairs debt rules' HP_DEBT_RSI_WINDOWS (30 primary / 25
    # secondary, deliberately NOT the equity grid — the equity-default 14
    # measured weaker; 6 added 2026-12-02, user-directed "rsi 6 should
    # also be present"), at the LATTICE's rank bars: per (window x tail)
    # of CURVE_RULE_RSI_TAILS the shifted top / bottom bars, the
    # recently-high / low states and their entry edges ride the lines
    # rows (2026-12-02, user-directed "debt signal should check from
    # analysis debt data rather than ad-hoc computation from somewhere
    # else" — the hedge_pairs debt rules read these columns instead of
    # recomputing the kernel), and the legacy per-window triple
    # (yrsi_{w} / yrsi_bar_{w} / recent_high_{w} — the primary top-2%
    # bar's high side) stays the UI overlay's contract; the kernel is
    # the shared analysis.trends _wilder_rsi.
    curve_rule_range_window: int = CURVE_RULE_RANGE_WINDOW
    curve_rule_rsi_windows: tuple[int, ...] = CURVE_RULE_RSI_WINDOWS
    curve_rule_rsi_tails: tuple[int, ...] = CURVE_RULE_RSI_TAILS
    curve_rule_rsi_tail_pct: int = 2
    curve_rule_rsi_rank_window: int = 252
    curve_rule_rsi_rank_min: int = 120
    # The MA TREND block (2026-12-16, CURVE_RULE_MA_WINDOWS above): the
    # yield's SMA per window + the above/below state + the cross edges +
    # the debt-sized alignment chain's score and full-stack edges.
    curve_rule_ma_windows: tuple[int, ...] = CURVE_RULE_MA_WINDOWS

    # --- the policy-bound signal (政策利率边界) ---------------------------
    policy_bound_window: int = POLICY_BOUND_WINDOW
    policy_bound_min_obs: int = POLICY_BOUND_MIN_OBS
    policy_bound_top_zone: float = POLICY_BOUND_TOP_ZONE
    policy_bound_floor_zone: float = POLICY_BOUND_FLOOR_ZONE
    policy_bound_entry_rank: float = POLICY_BOUND_ENTRY_RANK
    policy_bound_exit_rank: float = POLICY_BOUND_EXIT_RANK
    policy_bound_deep_rank: float = POLICY_BOUND_DEEP_RANK
    policy_bound_episode_k: int = POLICY_BOUND_EPISODE_K
    policy_bound_top_extreme: float = POLICY_BOUND_TOP_EXTREME
    policy_bound_floor_extreme: float = POLICY_BOUND_FLOOR_EXTREME
    policy_bound_warmup_rows: int = POLICY_BOUND_WARMUP_ROWS

    # --- the stock-bond see-saw signal (股债跷跷板) ------------------------
    seesaw_signal_driver_code: str = SEESAW_SIGNAL_DRIVER_CODE
    seesaw_signal_gauge_windows: tuple[int, ...] = SEESAW_SIGNAL_GAUGE_WINDOWS
    seesaw_signal_min_pairs: int = SEESAW_SIGNAL_MIN_PAIRS
    seesaw_signal_level_window: int = SEESAW_SIGNAL_LEVEL_WINDOW
    seesaw_signal_floor_pos: float = SEESAW_SIGNAL_FLOOR_POS
    seesaw_signal_band_pct: float = SEESAW_SIGNAL_BAND_PCT
    seesaw_signal_high_streak_run: int = SEESAW_SIGNAL_HIGH_STREAK_RUN
    seesaw_signal_deep_band_pct: float = SEESAW_SIGNAL_DEEP_BAND_PCT
    seesaw_signal_deep_high_streak_run: int = SEESAW_SIGNAL_DEEP_HIGH_STREAK_RUN
    seesaw_signal_quarter_window: int = SEESAW_SIGNAL_QUARTER_WINDOW
    seesaw_signal_quarter_band_pct: float = SEESAW_SIGNAL_QUARTER_BAND_PCT
    seesaw_signal_sell_episode_k: int = SEESAW_SIGNAL_SELL_EPISODE_K
    seesaw_signal_seesaw_gate: float = SEESAW_SIGNAL_SEESAW_GATE
    seesaw_signal_deep_floor_dlo_bp: float = SEESAW_SIGNAL_DEEP_FLOOR_DLO_BP
    seesaw_signal_rsi_window: int = SEESAW_SIGNAL_RSI_WINDOW
    seesaw_signal_blowoff_tail_pct: float = SEESAW_SIGNAL_BLOWOFF_TAIL_PCT
    seesaw_signal_bar_window: int = SEESAW_SIGNAL_BAR_WINDOW
    seesaw_signal_bar_min_periods: int = SEESAW_SIGNAL_BAR_MIN_PERIODS

    @property
    def curve_columns(self) -> tuple[str, ...]:
        """The stats.debt_treasury yield columns, ascending maturity."""
        return tuple(col for col, _ in self.curve_tenors)

    @property
    def treasury_fetch_columns(self) -> tuple[str, ...]:
        """All stats.debt_treasury columns read in one fetch: the 9 curve
        columns (PCA / Carry) plus the 3 composite mean columns (all / short
        / long) consumed by roof/floor and yield streaks."""
        return tuple(dict.fromkeys((
            *self.curve_columns,
            *self.roof_floor_tenors,
            *self.yield_streaks_tenors,
        )))

    @property
    def curve_years(self) -> tuple[float, ...]:
        """Each curve column's maturity in years (same order)."""
        return tuple(years for _, years in self.curve_tenors)

    @property
    def curve_tenor_codes(self) -> tuple[int, ...]:
        """Each curve column's 'bond_tenor' label code (same order — code
        order is ascending maturity, so ORDER BY tenor IS the curve)."""
        return tuple(BOND_TENOR_CODE[col[3:]] for col in self.curve_columns)

    @property
    def carry_suffixes(self) -> tuple[str, ...]:
        """The output-column tenor suffixes ("1y", "2y", ...)."""
        return tuple(col[3:] for col in self.curve_columns)

    @property
    def seesaw_suffixes(self) -> tuple[str, ...]:
        """The see-saw tenors' output-column suffixes ("1y", ..., "30y")."""
        return tuple(col[3:] for col in self.seesaw_tenors)

    @property
    def yield_streaks_treasury_legs(self) -> tuple[tuple[str, int], ...]:
        """The treasury streak series: each (cb_<tenor> column,
        'bond_tenor' label code) pair (same order)."""
        return tuple(
            (col, BOND_TENOR_CODE[col[3:]])
            for col in self.yield_streaks_tenors
        )

    @property
    def roof_floor_treasury_legs(self) -> tuple[tuple[str, int], ...]:
        """The treasury roof/floor series: each (cb_<tenor> column,
        'bond_tenor' label code) pair (same order)."""
        return tuple(
            (col, BOND_TENOR_CODE[col[3:]])
            for col in self.roof_floor_tenors
        )


CONFIG = DebtAnalyticsConfig()
