"""analysis.analysis_signals.config — the RULE-TIER constants.

The redesigned tier (2026-10-14): signal_rules (the engine entry +
the SELF-ADAPTIVE per-cell rule_params) populates history_signals by
replay. The constants here are the shared
evaluation contract (gates, floors, the forward blend, the episode
merge) and the family parameter grids the engines measure candidate
cells against; per-family trigger semantics live in each family's
engine module, the family knowledge in static.signal_rules_docs.

Fetch-layer vocabulary (the surviving fetch/ package reads these):
SEC_TYPE_IDENTITY_TABLE / UNCLASSIFIED_CLASS / RSI_WINDOWS /
BOLL_WINDOWS.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# fetch-layer vocabulary (fetch/inputs/_shared.py + family fetchers)
# ---------------------------------------------------------------------------
SEC_TYPE_IDENTITY_TABLE = {
    "etf": "stats.etf_identity",
    "index": "stats.index_identity",
    "stock": "stats.stock_identity",
}
UNCLASSIFIED_CLASS = "UNCLASSIFIED"

RSI_WINDOWS = (3, 6, 10, 14, 20, 60)
BOLL_WINDOWS = (5, 20, 60)
MA_WINDOWS = (20, 60, 120, 252)

# ---------------------------------------------------------------------------
# the shared evaluation contract (how a rule cell is judged)
# ---------------------------------------------------------------------------
# dir_ave: the FIXED forward blend — next 0.10 / 3d 0.15 / 5d 0.50 /
# 10d 0.15 / 20d 0.10 (fractions of the trading-day horizon, % space)
FORWARD_BLEND_DAYS = (0, 3, 5, 10, 20)
FORWARD_BLEND_WEIGHTS = (0.10, 0.15, 0.50, 0.15, 0.10)

# the equity asymmetry IS the design: sharp falls revert (the buy needs
# a measured edge), sharp rises continue (the sell is EXIT TIMING for
# longs — any non-negative edge qualifies); sells are structurally
# thinner under positive drift. LOOSENED 2026-10-16 (the moderate step,
# user-directed): buy bar 0.75% -> 0.25%, floors 4/3 -> 3/2. The FLOOR
# stopped being a gate 2026-10-19 (user-directed): it no longer blocks
# thin cells — it is the CONFIDENCE REFERENCE instead. A cell under its
# floor trades at sample_scale = min(n / floor, 1) of the confidence
# (the starvation wait logic retired); the dir_ave bar remains the only
# verdict — a cell below it is measured-out and emits nothing
GATE_DIR_AVE_MIN = {"buy": 0.0025, "sell": 0.0}
SAMPLE_FLOOR = {"buy": 3, "sell": 2}

# the NEGATIVE-CONFIDENCE REJECT tier (2026-11-16, user-directed — the
# semantics live in engines/reject.py, a module fully SEPARATE from the
# positive-confidence path): a cell whose best candidate measures a
# sign-aligned dir_ave strictly below this bar emits its REAL action at
# NEGATIVE confidence — REJECT the action at this price (a negative SELL
# means "do not sell here", NEVER "buy"); the weak band [this bar, the
# side's gate bar) stays silent (unproven, not rejected). The magnitude
# is the measured negative dir_ave depth/starvation-scaled, mirrored
# against CONFIDENCE_CAP_PCT.
# HIGH-CONFIDENCE BAR (2026-11-18, user-directed "only reject on high
# confidence, there should be very few no action than action"): the bar
# moved OFF zero to a DEEPLY negative level — only a strongly losing
# measured mean may claim against its action (hairline negatives join
# the silent band; at −2.0% about 38% of the 2026-11-16 hairline-era
# rejects would still qualify — ~8% of the action-rule count, with
# recorded confidences ≈ −150..−600bp after the depth/starvation
# scales). 8× the buy gate bar in the adverse direction.
REJECT_DIR_AVE_MAX = -0.02

# the SIGNAL-CLUSTER PROBATION (2026-11-18, user-directed "implement
# signal cluster that if a signal is 1st appeared in past 20d, do not
# set to reject"): a rule cell whose SYSTEM BIRTH — its first-ever
# history_signal_performance snapshot date, the never-purged record of
# when the cell first MEASURED anything — falls within the past N of
# the code's own traded rows before the prepared frame's horizon is
# still FRESH: the reject tier may not claim against its action yet,
# so the cell stays silent exactly like the weak band above (both
# sides — a fresh negative SELL would render the UI's "NO SELL" chip,
# suppressed the same as a fresh "NO BUY"). TRADING rows, not calendar
# (the code's own traded rows define the window, the same convention
# as the episode absorb). NOTE the in-frame first-trigger reading is
# structurally implied, never a guard: the measurement itself needs a
# FULL 20d forward blend realized, so every reject's earliest trigger
# is already >= 20 traded rows old. The births ride one scoped SQL
# read (sql_views .../rule_base/cell_birth_dates.sql) into
# RejectEval.select (engines/reject.py); the LIVE tier inherits the
# probation (a suppressed cell emits no rule row to fire).
REJECT_FIRST_APPEARANCE_DAYS = 20

# the NO-ACTION OVERLAY TIER (2026-11-18, user-directed — the module
# engines/no_action, fully independent of the positive-confidence
# path and of engines/reject.py; docs/no_action_module_design_
# 2026-11-18.md): per-family trigger-time INVALIDATION conditions +
# the cross-family FATIGUE filter, marking FIRED POSITIVE days only
# (overlay — never a suppression), written to the tier's OWN table
# analysis_signals.no_action_signals. VERY CONSERVATIVE by contract:
# calibration-gated rules (temp_scripts/no_action_calibration_
# study.py — a rule ships only with measured separation AND rarity
# <= NO_ACTION_MAX_SHARE), run-time audit digest, and the standing
# asymmetry (never a BUY-side plunge rule). Flip False for the A/B
# isolation check (positive tables must stay bit-identical).
NO_ACTION_ENABLED = True

# the CALIBRATION VERDICT (2026-11-18, temp_scripts/
# no_action_calibration_study.py — the shipping gate): of the study
# doc's candidate rules only boll_squeeze_breakdown SEPARATES on
# the fired population (marked 1.36% vs kept 2.30% aligned blend at
# the tercile cut — the 2026-10-16 honest negative reproduced
# INSIDE the fired set); every other candidate marked populations
# that measure BETTER, not worse — the positive tier's measured
# GATES already absorbed their invalidation (a cell fires only
# where its population measured positive; the noisy corners were
# measured out), and within what still fires the conditions select
# STRONGER events, not weaker. The retired rules stay implemented
# (the vocabulary + the audit machinery) but OUT of the active set;
# re-activate only with new measurements. THE FATIGUE FILTER IS
# RETIRED THE SAME WAY: same-type recency marks the CRISIS CLUSTERS
# (marked buys 3.23% vs kept 1.75% aligned blend at N4/W20, every
# family, both actions, every cell of the N x W grid) — marking
# them no-action would advise against the system's best signals.
# THE HURT RE-STUDY (2026-11-19, full universe — temp_scripts/
# no_action_hurt_study.py + docs/no_action_hurt_study_2026-11-19.md)
# re-confirmed every retirement AT SCALE and measured the damage:
# fatigue marks the crisis clusters (bollinger fatigue marked buys
# +3.97% @ 84% hit vs kept +1.71% — the record's best cohort;
# mov_rsi +3.18% @ 75%), ma_whipsaw and boll_bandwalk_sell marked
# BETTER populations in 7/7 years each (the whipsaw-range reclaims
# bounce hardest; the band-walk sells capture the deepest rolls),
# macd_chop marks ~1/3 of the family with both actions better,
# rebound_pe_deadzone marked better 4/6 years, rsi_bandwalk_sell is
# vacuous (marks ~100% of fired sells). The shipped squeeze rule is
# the ONLY candidate whose marked population measures worse — and
# it does so in 6-7 of 7 years at every cut of the sweep.
#
# THE PER-FAMILY NOISE STUDY (2026-11-27, user-directed — docs/
# no_action_noise_study_2026-11-27.md; harness temp_scripts/
# noise_study/_harness.py): one sub-agent study per family on the
# fired population, every scenario swept across bars with a
# WITHIN-CELL contrast, month-block bootstrap CIs, date-equal means
# and a vol-normalization scale test. Its cross-family finding: the
# noise state is a QUIET market, not a choppy one — signals fired out
# of a COMPRESSED close range (buys) or inside a VOLATILITY
# CONTRACTION (sells) underperform in most families, and for macd the
# noise is the AMPLITUDE of the cross (a tiny-histogram cross-up),
# never its frequency (the flip-count axis — the user's own example
# — measured INVERTED at every cut: more flips = better crosses). Ten
# rules join the active set below; every one passes the whole strict
# gate in its production form (marked worse in mean AND hit, within-
# cell CI excluding 0, early/late halves agreeing, >= 2/3 years,
# share < 3%):
#   rf_squeeze_break / rsi_squeeze_buy / mom_squeeze_buy /
#   rebound_squeeze_buy / crowd_squeeze_buy  — NO BUY, quiet_market
#     range bars (NO_ACTION_QUIET_RANGE_*); rebound's marked cohort
#     measures NEGATIVE (-0.01% vs +1.31%)
#   rsi_quiet_sell / boll_quiet_sell / ma_quiet_sell / macd_quiet_sell
#     — NO SELL, the vol-contraction bars (NO_ACTION_QUIET_VOL_RATIO);
#     bollinger / ma_cross / macd marked cohorts measure NEGATIVE
#   macd_tiny_cross — NO BUY, NO_ACTION_MACD_TINY_HIST_REL
# RETIRED 2026-11-28 (the scope audit, docs/no_action_noise_study_
# 2026-11-27.md section 10.6.3): boll_squeeze_breakdown — it never
# passed the within-cell leg (CI [-8,+123]) and once each trigger date
# counts once it is FLAT (marked dates +0.62% vs kept dates +0.45%: a
# -17bp gap [-68,+43], 3/7 years, same-date -19bp; both sub types:
# -17bp / +7bp). The row-level gap is kept rows piling into the
# crisis-rebound dates. The class stays for the vocabulary (label 2).
# The study is IN-SAMPLE (2020-2026): the run-time audit digest below
# is the forward check — a rule whose marked population stops
# measuring worse is retired at the next calibration pass.
NO_ACTION_ACTIVE_RULES = (
    "rf_squeeze_break",
    "rsi_squeeze_buy",
    "mom_squeeze_buy",
    "rebound_squeeze_buy",
    "crowd_squeeze_buy",
    "rsi_quiet_sell",
    "boll_quiet_sell",
    "ma_quiet_sell",
    "macd_quiet_sell",
    "macd_tiny_cross",
    "rsi_chop_sell",
    "rebound_volcontr_buy",
    "rf_floor_quiet_buy",
    "mom_lone_buy",
    "mom_lone_sell",
    "rsi_lone_buy",
    "crowd_lone_sell",
    "ma_thin_turnover_buy",
    "macd_panic_sell",
    "crowd_lone_washout_buy",
    "crowd_quiet_sell",
)
NO_ACTION_FATIGUE_ENABLED = False

# the FATIGUE filter (implemented + calibrated, RETIRED — see the
# verdict above): >= this many DISTINCT FIRED DAYS of the
# (code, signal_type, action) within the trailing window of the
# code's own traded rows (STRICTLY BEFORE the fired day) marks the
# fired days beyond the bar; the calibration swept N {3,4,5} x
# W {10,20,40} and every grid cell measured the marked population
# better than the kept one.
NO_ACTION_FATIGUE_MIN_DAYS = 4
NO_ACTION_FATIGUE_WINDOW_ROWS = 20

# bollinger's bandwidth percentile memory (sigma20/sma20 trailing
# quantiles, shifted — the day never sets its own bar). The squeeze
# cut is the bottom NO_ACTION_BOLL_SQUEEZE_Q quantile of the code's
# own trailing bandwidth. THE CUT (2026-11-19 full-universe sweep,
# temp_scripts/no_action_hurt_study.py): every deeper cut keeps the
# separation (marked vs kept aligned blend — q0.10 0.66% vs 1.86% at
# 10.5% share, q0.05 0.74% vs 1.79% at 5.5%, q0.03 0.81% vs 1.76% at
# 3.3%, q0.02 0.76% vs 1.75% at 2.4%; separation 6-7 of 7 years at
# every cut) — the shipped cut is the DEEPEST one meeting the
# tightened < 3% rarity budget (q0.03 measured 3.29% — over).
NO_ACTION_BOLL_BW_WINDOW = 255
NO_ACTION_BOLL_BW_MIN_PERIODS = 60
NO_ACTION_BOLL_SQUEEZE_Q = 0.02

# ma_cross whipsaw: below->above MA flips in the trailing traded
# rows (per fired sub type's own window: ma20_cross counts gap20,
# ma60_cross gap60)
NO_ACTION_MA_WHIPSAW_FLIPS = 3
NO_ACTION_MA_WHIPSAW_WINDOW = 20

# macd chop: distinct cross flips in the trailing rows AND the
# trigger's |histogram| below its own trailing p-quantile (shifted)
NO_ACTION_MACD_CHOP_EPISODES = 2
NO_ACTION_MACD_CHOP_WINDOW = 10
NO_ACTION_MACD_HIST_PCTL = 0.25

# macd's noise-scale cross (2026-11-27, the noise study): NO BUY when
# the cross-up day's |histogram| / price is below this — the lines
# barely separated. Measured: marked +0.11% vs kept +0.94% at 2e-5
# (2.3% of fired buys), within-cell +74bp, 5/7 years; monotone in
# the cut (1.5e-5: 1.8% share, 4/7 years — too thin; 2.5e-5: 2.8%).
NO_ACTION_MACD_TINY_HIST_REL = 2e-5

# the QUIET-MARKET rules (2026-11-27, the noise study — the
# *_squeeze_buy / rf_squeeze_break NO BUY pair with the *_quiet_sell
# NO SELL rules; bars per family, measured in the PRODUCTION form on
# the close series the prepared frame carries):
#   NO_ACTION_QUIET_RANGE_WINDOW[PCT]: (max price - min price) / price
#     over the trailing window below the PCT bar — the compressed
#     range. Marked vs kept at the shipped bar (share of fired buys):
#     rf_break 20 < 5.5%: +0.32% vs +2.75% (1.8%), +163bp, 6/7 years —
#       RE-SCOPED to the FLOOR side (2026-11-27, by-side re-measurement):
#       floor +0.04% / 56% hit vs kept +3.12% / 76% (1.5%), +202bp,
#       7/7 years; on the roof side the same compression is healthy
#       (+1.33% / 73%, +17bp [-111,+148]) — an upside breakout out of a
#       compressed base is the squeeze that works
#     mov_rsi 60 < 6%: +0.43% vs +2.09% (1.3%), +89bp, 6/6 years
#     momentum 20 < 4%: +0.85% vs +2.68% (1.4%), +98bp, 6/6 years
#     rebound 20 < 3%: -0.01% vs +1.31% (1.7%), +73bp, 6/6 years
#     crowdedness 20 < 2.5%: +0.41% vs +1.40% (2.3%), +44bp, 7/7
#       years (holds under date-equal weighting)
#   NO_ACTION_QUIET_VOL_RATIO: rv20 / (its own trailing-252-row mean,
#     shifted) - 1 below the bar — the volatility contraction. NO
#     SELL (share of fired sells):
#     mov_rsi -0.60: +0.18% vs +1.42% (1.3%), +102bp, 3/3 years
#     bollinger -0.60: -0.22% vs +0.95% (1.1%), +93bp, 3/4 years
#     ma_cross -0.575: -0.92% vs +0.48% (0.6%), +165bp, 6/7 years
#     macd -0.525: -0.75% vs +0.57% (1.9%), +143bp, 4/6 years
# The vol bar is per family (one constant leaves macd with too few
# marks to separate); each is the widest cut under the 3% budget
# whose within-cell CI excludes 0.
NO_ACTION_QUIET_RANGE_WINDOW = {
    "rf_break": 20, "mov_rsi": 60, "momentum": 20, "rebound": 20,
    "crowdedness": 20,
}
NO_ACTION_QUIET_RANGE_PCT = {
    "rf_break": 0.055, "mov_rsi": 0.06, "momentum": 0.04,
    "rebound": 0.03, "crowdedness": 0.025,
}
NO_ACTION_QUIET_VOL_RATIO = {
    "mov_rsi": -0.60, "bollinger": -0.60, "ma_cross": -0.575,
    "macd": -0.525,
    # the BUY-side twin (`rf_floor_quiet_buy`, the FLOOR sub types
    # only — third batch 2026-11-27), at -0.38: +0.34% / 49% hit, median
    # -0.03% vs kept +3.10% / 76% (1.2% of fired buys; pooled
    # [+109,+419], 7/7 years, halves +265/+298); risk-adjusted the
    # marked cohort earns a fifth of the kept's — not a vol-scale
    # effect. On the ROOF side the same contraction is the family's
    # BEST cohort (+5.6% / 93%). THE BAR IS BUDGET-BOUND: at -0.36 the
    # union with the squeeze rule measured 2.8% on the study cache but
    # 3.05% in production (the pipeline flags OVER BUDGET — its frame
    # marks ~7% more rows than the cache), so it moved to -0.38
    # (~2.7%). From -0.37 down the within-cell CI touches 0 (-2bp
    # with 4,000 resamples); every other leg holds.
    "rf_break": -0.38,
    # crowdedness (2026-11-28, the `crowd_quiet_sell` rule — the
    # tech_euphoria rule-type study; scoped to the crowd_tech_euphoria
    # sub type, the pile-in sells do not separate): at -0.35 the marked
    # cohort is -0.01% / 52% (FAILS the sell gate on its own) vs kept
    # +1.18% / 68% — 418 marks, 1.32% of the fired sells (1.70% in union
    # with `crowd_lone_sell`), within-cell +127 [+46,+200], pooled
    # [+41,+192], 5/7 years, halves +114/+165, hit gap 16pp, date gap
    # +101 [+48,+148]. Monotone in the bar; -0.30 would be the widest
    # cut that fits alone (2.18%) but its marked cohort still earns
    # +0.17% and the date gap is thinner (+79 vs +101).
    "crowdedness": -0.35,
}

# the RANGE-BOUND sell (2026-11-27 second batch, the mov_rsi family
# study — the `rsi_chop_sell` rule): NO SELL when the Kaufman
# EFFICIENCY ratio over the trailing window (|net change| / path
# length) is below the bar — the curve oscillates without net travel,
# so the exhaustion reading is a drift, not a blow-off. This is the
# measured form of the "frequent fluctuation" intuition: direction-
# change COUNTS do not separate in any family, oscillation without
# displacement does — on the SELL side. Measured on mov_rsi sells
# (production form): er20 < 0.08: -0.41% vs kept +1.44% (1.4% share,
# within-cell +191bp, 6/6 yrs); < 0.09 (SHIPS since 2026-11-28):
# -0.22% / 44% hit vs +1.44% / 74% (165 marks, within-cell +179bp
# [+74,+305], 5/6 yrs); < 0.10: -0.18% (181 marks). The bar moved
# 0.10 -> 0.09 because the run's per-action share check flagged the
# sell side at 3.09% of the family's fired sells (the contract,
# NO_ACTION_MAX_SHARE, is per ACTION; the run's combined line read
# 2.5%) — at 0.09 the combined sell share is 2.93%. Monotone in the
# cut; no separation on buys (+2.46% vs +2.04%); ZERO overlap with
# `rsi_quiet_sell`. The same mechanism with the 60-row efficiency did
# NOT survive the robustness legs in bollinger / ma_cross / macd
# (within-cell CIs straddle 0, 3-4 of 7 yrs).
NO_ACTION_QUIET_CHOP_WINDOW = {"mov_rsi": 20}
NO_ACTION_QUIET_CHOP_ER = {"mov_rsi": 0.09}

# the VOLATILITY LULL (2026-11-27 second batch, the rebound family
# study — the `rebound_volcontr_buy` rule): NO BUY at a CAPITULATION
# trigger when rv20 / rv60 - 1 is below the bar — the 20-row realized
# volatility contracted against its own 60-row level. A capitulation
# is a volatility event; a quiet trough break is a drift. Measured on
# the capitulation buys (production form): < -0.35: -0.64% (3.1%
# share — over budget); < -0.38: -1.00% / 31% hit (1.8%, within-cell
# +179bp); < -0.40 (SHIPS): -1.06% / 29% hit vs kept +1.17% / 61%
# (1.3%, pooled CI [+109,+306], within-cell +201bp [+49,+279], 5/7
# yrs — not 2021 (10 marks, +1.44%) / 2025 (13 marks, +1.73%));
# < -0.42: -0.90% (0.9%, within-cell CI straddles 0). Harm monotone
# across horizons (3d -0.45% -> 20d -2.43%); the vol-normalized delta
# is +1070 (genuine, not a scale effect). NOT generic: the same lull
# on rebound RECLAIM buys measures fine (+0.53% / 70%), and in
# ma_cross / crowdedness the raw separation is a vol-scale effect only
# (the vol-normalized delta vanishes); bollinger / momentum do not
# separate within the cell.
NO_ACTION_VOL_LULL_RATIO = {"rebound": -0.40}

# the ORDERLY-DECLINE BOUNCE (2026-11-27, the ma_cross family study —
# the `ma_orderly_bounce_buy` rule): IMPLEMENTED, NOT ACTIVE. Row-
# weighted it passes every leg — an MA reclaim cross that is the first
# bounce of an orderly decline (the 20-row Kaufman efficiency ratio
# at/above the bar with a net DOWN 20-row move) measures +0.82% / 61%
# hit vs kept +2.49% / 70% on the ma20_cross buys (within-cell
# +181bp [+84,+265], 6/7 yrs), weak at 3/5/10 days and recovered by
# day 20. But the marked days CLUSTER, and once each day counts once
# the contrast nearly vanishes: marked dates +0.83% / 59% vs kept
# dates +0.99% / 62% (a 16bp gap, same-month CI [-25,+48]; the shipped
# rules show 44-99bp there). The row-weighted gap is mostly kept rows
# piling into a few market-wide rally days — not a property of the
# marked signal. Re-activate only with date-level evidence.
NO_ACTION_ORDERLY_MOVE_WINDOW = 20
NO_ACTION_ORDERLY_ER = {"ma_cross": 0.175}

# the MARKET-PARTICIPATION rules (2026-11-27 fourth batch — the
# `*_lone_*` rules, engines/no_action/participation.py): NO <action>
# when at most NO_ACTION_LONE_MAX_CODES[family] DISTINCT indices fire
# that action that day (counted over the run's own fired rows). An
# index signal's edge is the market-wide move; a trigger the market
# did not join is an idiosyncratic move. The cleanest axis of the
# study — a marked day has <= the bar's firing indices, so it cannot
# be a clustering artefact. Measured:
#   momentum 1 — buys +0.51% / 62% hit vs kept +2.67% / 79% (0.9%,
#     within-cell +216bp [+135,+282], 6/6 yrs, halves +204/+210);
#     sells +0.46% / 64% vs +1.91% / 78% (1.8%, +169bp [+93,+251],
#     6/6). Budget-bound: <= 2 puts the buys' union with
#     mom_squeeze_buy at 3.3%.
#   mov_rsi 1 — buys +0.64% / 62% vs +2.08% / 73% (0.9%, +99bp
#     [+33,+165], 6/6); union with rsi_squeeze_buy 2.1%.
#   crowdedness 3 — sells -0.50% / 48% vs +1.26% / 69% (1.7%, +178bp
#     [+96,+262], 6/7); monotone in the count (31+ indices: +2.02% /
#     78%). <= 4 would sit at 2.9%.
# The same state separates in bollinger (buys -0.30% / 48% vs +1.74%
# / 69%, sells +0.07% / 52% vs +0.96% / 65%), macd buys (-0.00% / 48%
# vs +0.94% / 58%) and rf_break buys (+0.69% / 56% vs +2.74% / 73%,
# 7/7 — the ROOF side too) — NOT shipped: those families are at the
# 3% budget already (docs/no_action_noise_study_2026-11-27.md 10.5).
# The count is over the run's CODE SCOPE, so a narrow scope would read
# every trigger as lone: below NO_ACTION_LONE_MIN_UNIVERSE codes in
# the run the rules never mark.
NO_ACTION_LONE_MAX_CODES = {"momentum": 1, "mov_rsi": 1, "crowdedness": 3}
NO_ACTION_LONE_MIN_UNIVERSE = 100
# the washout-scoped lone-buy form (2026-11-28, the tech_washout
# rule-type study — the `crowd_lone_washout_buy` rule): a separate bar
# from the sell side's 3 — family-wide firing codes <= 5 scoped to the
# washout sub types. 0.4% own share, union with crowd_squeeze_buy
# 2.68% (fits); stronger cuts are over budget. Measured: -0.40% / 44%
# vs kept +1.99% / 71% (within +195 [+98,+286], 6/7 yrs, halves
# +175/+324, date-equal +118 [+28,+214]).
NO_ACTION_WASHOUT_LONE_CODES = {"crowdedness": 5}

# the THIN-TURNOVER rule (2026-11-28, the `ma_thin_turnover_buy` rule —
# the turnover seam the user directed "from build stats as src to load
# to analysis then to signal"): NO BUY at a ma252_gap deep-gap trigger
# when the day's trading_amount is below the bar share of its own 252d
# turnover MA (analysis.mov_ave_trading_amt.trading_amt_ma252 — the raw
# ratio every family's input fetch carries as `amt_ratio`, kept in the
# prepared frame by finalize_input_frame since 2026-11-28). A deep gap
# on an index nobody is trading has no displacement behind it.
# Measured in the exact production form on the ma252_gap buys:
#   < 0.70 (SHIPS): +0.06% / 51% hit, median +0.06% vs kept +1.84% /
#     67% (1.6% of fired buys; within-cell +162bp [+94,+225], pooled
#     [+67,+306], 4/6 yrs, halves +147/+235, date-equal +0.17% vs
#     +0.60%, 123/141 codes; risk-adjusted the marked cohort earns a
#     22nd of the kept's — not a scale effect)
#   < 0.7722: +0.21% / 53% (2.4%, within +163 [+101,+233], date-level
#     +45bp [-9,+56]); < 0.80: +0.28% (2.8% — production inflates the
#     cache's shares, per the rf_break OVER BUDGET lesson, so the wide
#     cuts are not taken). ma120_gap in the same state is weaker
#     (within +81 [+20,+133], date-equal marked NOT below kept) and is
#     NOT scoped. The turnover seam serves the other families' future
#     measurements too (thin turnover separated in mov_rsi / momentum /
#     rf_break / rebound buys in the quintile pass, but never passed
#     the strict gate there).
NO_ACTION_THIN_TURNOVER_RATIO = {"ma_cross": 0.70}

# the PANIC-WINDOW sell (2026-11-28, the `macd_panic_sell` rule — the
# macd_cross_dn rule-type study; quiet_market.py VolPanicSell): NO SELL
# at a trigger inside the Daniel-Moskowitz PANIC window — rv20/rv60-1
# at/above the bar (vol EXPANSION against its own 60-row level) AND the
# 60-row net move <= 0 (a declining market; the decline leg is
# load-bearing — without it the same vol state does not separate).
# Crashes cluster in the panic window and the following move is the
# rebound, so an exit-timing sell fires latest and harvests the
# bounce. Measured on the macd cross-down sells: marked -1.31% / 30%
# hit vs kept +0.56% / 60% (1.0% of fired sells; within-cell +222bp
# [+37,+393], pooled [+74,+286], 7/7 years, halves +185/+174,
# date-equal -0.76% / +0.44%); 0 overlap with macd_quiet_sell
# (disjoint vol states). THE BAR IS BUDGET-BOUND: the p90 form (2.9%
# share at 0.29, +133bp [+47,+214], 7/7) also passes every leg but
# its union with the quiet sell would sit at ~4.7%; the p95 bar keeps
# the union at 2.8%. The p95 value measured 0.3969 on the study
# cache's fired-macd-sell rv_ratio_20_60 (n 13,794); the shipped
# constant is the rounded 0.40.
NO_ACTION_PANIC_VOL_RATIO = {"macd": 0.40}
NO_ACTION_PANIC_MOVE_WINDOW = 60

# rebound's PE dead zone (the 2026-10-26 barbell): today's PE among
# the code's own PRIOR readings (stats.index_valuation, >= the min
# observations) inside [lo, hi) — not cheap enough to be the floor,
# not rich enough for the violent snapback (middle PE has NO 60d
# edge)
NO_ACTION_PE_DEADZONE = (0.4, 0.6)
NO_ACTION_PE_MIN_PERIODS = 252

# the recorded negative confidence per reason (bp) — a SMALL
# DELIBERATE magnitude: the marker is the product, the magnitude a
# severity hint. Keys are the no_action_reason label vocabulary
# (static.label_dim + _common.labels.NO_ACTION_REASON_CODE + the TS
# mirror).
NO_ACTION_CONF_BP = {
    "fatigue": -120,
    "rsi_bandwalk_sell": -150,
    "boll_squeeze_breakdown": -150,
    "boll_bandwalk_sell": -100,
    "ma_whipsaw": -100,
    "rebound_pe_deadzone": -150,
    "macd_chop": -100,
    # the 2026-11-27 noise-study rules — the same deliberate
    # magnitude as the shipped squeeze rule
    "rf_squeeze_break": -150,
    "rsi_squeeze_buy": -150,
    "mom_squeeze_buy": -150,
    "rebound_squeeze_buy": -150,
    "crowd_squeeze_buy": -150,
    "rsi_quiet_sell": -150,
    "boll_quiet_sell": -150,
    "ma_quiet_sell": -150,
    "macd_quiet_sell": -150,
    "macd_tiny_cross": -150,
    "rsi_chop_sell": -150,
    "rebound_volcontr_buy": -150,
    "ma_orderly_bounce_buy": -150,
    "rf_floor_quiet_buy": -150,
    "mom_lone_buy": -150,
    "mom_lone_sell": -150,
    "rsi_lone_buy": -150,
    "crowd_lone_sell": -150,
    "ma_thin_turnover_buy": -150,
    "macd_panic_sell": -150,
    "crowd_lone_washout_buy": -150,
    "crowd_quiet_sell": -150,
}

# the rarity budget (TIGHTENED 2026-11-19, user-directed — the hurt
# study): no-action rows stay under this share of the family's
# same-action positive fired rows — < 3%, down from 10%. The hurt
# study's full-universe re-measurement put the retired candidates'
# shares at 4-34% of their families (macd_chop ~1/3) — dilution this
# wide marked BETTER-than-kept populations every time; rarity is the
# first line of defense. Logged in the run summary (the OVER BUDGET
# flag); a rule that cannot meet it at any separating cut does not
# ship. The combined negative tier — rejects + no-action — stays
# well under the positive count.
NO_ACTION_MAX_SHARE = 0.03

# the POOLED EVIDENCE TIER (2026-10-16): the per-cell floors cannot
# reach statistical significance — a typical index's per-event blend
# sigma is ~2.6%, so n=3 gives SE ~1.5% and the 0.25% cell bar is
# ~0.16 SE (a zero-edge cell passes ~44% of the time; reaching t=2 at
# that bar needs n~450 per cell, unreachable). The BUY side's edge
# claim therefore lives at the (sub_type, action) POOLED population —
# every winning cell's measurable triggers across codes, judged by
# t-stat + expanding-year sign consistency (the graduation studies'
# discipline, formalized into the gate). SELL stays cell-gated only
# (exit timing — the equity asymmetry). A pooled FAILURE drops the
# buy side's trading rows and replayed history for that run
# (measured-out semantics) — since the 2026-10-19 starvation retreat
# there is no wait population to survive the demotion.
POOLED_DIR_AVE_MIN = 0.0025   # the pooled bar mirrors the cell bar
POOLED_T_STAT_MIN = 1.0       # one-sided ~84% — honest at small n
POOLED_MIN_N = 10             # the FULL-CONFIDENCE reference (the
                              # 2026-10-19 pooled starvation retreat: n
                              # between POOLED_TRADE_FLOOR and this
                              # trades at min(n / this, 1) of the
                              # confidence — see POOLED_TRADE_FLOOR)
POOLED_YEAR_MIN_N = 5         # a year counts toward sign consistency
# the POOLED STARVATION RETREAT (2026-10-19, user-directed — the
# per-cell starvation retreat one level up): the pooled n floor above
# stopped BLOCKING a statistically-significant side. A BUY population
# whose t-stat clears POOLED_T_STAT_MIN, whose mean clears the bar and
# whose measurable years are sign-majority positive TRADES at the
# pooled completeness scale min(n / POOLED_MIN_N, 1) of the confidence
# (the options families' 3-code universes pinned every strong crisis
# population under n=10: the 2026-10-19 rebuild measured ow_put buy
# n=7 +6.17% t=3.96 and ovix_spike n=9 +3.33% t=4.55 — both REJECTED
# on n alone). Below POOLED_TRADE_FLOOR the side still has no claim at
# all (demoted, emits nothing) — and the t/bar/year legs stay verdict
# legs; only n became a confidence reference.
POOLED_TRADE_FLOOR = 3

# one signal per EPISODE: the episode anatomy constants
# (REENTRY_EXIT_DAYS and the tail-episode parameters) moved 2026-10-15
# into the consolidated analysis.trends component
# (analysis.trends.episodes) — import them from there. The trend
# classifier's parameters likewise (analysis.trends.trend_state).

# the confidence scale's unit is PERCENT (rule_params.confidence.
# base_pct — the cell's measured dir_ave); the history/live record
# columns stay on the INTEGER basis-point scale (×100), so the pct cap
# mirrors CONFIDENCE_CAP_BP / 100
CONFIDENCE_CAP_PCT = 100.0
CONFIDENCE_CAP_BP = 10_000

# ---------------------------------------------------------------------------
# mov_rsi — the RSI percentile family
# ---------------------------------------------------------------------------
# bars are PER-CODE ADAPTIVE percentile quantiles over the trailing
# window (never fixed 30/70); the tail pcts are the nested carving grid
# (3% ⊃ 2% ⊃ 1% — a deep breach counts once, at its deepest claim)
RSI_TAIL_PCTS = (1, 2, 3)
RSI_BAR_WINDOW_DAYS = 2520   # trailing 10y
RSI_BAR_MIN_PERIODS = 252
# the rules-era ENTRY grid: 14 the Wilder classic + 10 the measured
# best buy window (2026-10-15 window study, temp_scripts/
# rsi_window_study/: rsi10_1pct +1.91% @72.2% pooled vs rsi14_1pct
# +1.68% @66.1%; positive 8/10 codes, 5/6 years) + 6 the study's
# runner-up, added 2026-10-16 after the rules-era reproduction
# (temp_scripts/subrule_candidates_study.py: rsi6_1pct pooled buy
# +1.78% @71.2 hit — the study's own number — and gate-passing buy
# cells at every tail pct; the sell side stays pooled-negative and
# the per-cell sell gate keeps it exit-timing only). The fetch
# layer's RSI_WINDOWS (3, 6, 10, 14, 20, 60) stays the data superset.
RSI_ENTRY_WINDOWS = (14, 10, 6)

# the Wilder FAILURE SWING (2026-11-19, the RSI canon study's graduate —
# temp_scripts/rsi_new_rules_study.py: rsi14 +1.78% hit 73% t=3.07,
# rsi10 +2.14% hit 75% t=3.38 pooled on the tail3 episode population;
# BUY-ONLY — the sell side unmeasured, never symmetrized): inside a
# tail3 breach episode the trough (min RSI within the first
# RSI_FSWING_TROUGH_WINDOW rows), the bounce high (max RSI in the next
# RSI_FSWING_BOUNCE_WINDOW rows), the re-dip that HOLDS above the
# trough (a new low is ordinary continuation, not a failure swing),
# and the trigger = the first RSI cross back above the bounce high
# within RSI_FSWING_HORIZON rows of the trough (a pattern segment
# shorter than RSI_FSWING_MIN_SEG is noise). The sub types ride
# RSI_FSWING_WINDOWS (rsi6 unmeasured — do not add).
RSI_FSWING_WINDOWS = (14, 10)
RSI_FSWING_TROUGH_WINDOW = 40
RSI_FSWING_BOUNCE_WINDOW = 20
RSI_FSWING_HORIZON = 60
RSI_FSWING_MIN_SEG = 5

# ---------------------------------------------------------------------------
# boll_std — the Bollinger fixed-σ family
# ---------------------------------------------------------------------------
# bars are FIXED ±kσ (population σ, ddof=0 — z already IS the Gaussian
# depth score); the ks are the nested carving grid (3σ ⊃ 2.5σ ⊃ 2σ — a
# deep breach counts once, at its deepest claim)
BOLL_KS = (2.0, 2.5, 3.0)

# ---------------------------------------------------------------------------
# ma_cross — the price-vs-MA event family
# ---------------------------------------------------------------------------
# cross (buy): the first close back ABOVE the MA conditioned on the
# CROSS EXCESS — the signed discount at the last below-day; the engine
# picks the per-(code, trend) bar from the candidates
MA_CROSS_EXCESS_CANDIDATES = (-0.01, -0.02, -0.03)
# gdepth (buy ONLY): the raw-gap band breach below the MA; NO top side
# (deep above the MA is momentum — the measured asymmetry)
MA_GDEPTH_BAR_CANDIDATES = (-0.03, -0.05, -0.08)
# retest (sell): an MA breakdown closing a re-test rally whose
# above-episode started within the window of the previous episode's end
MA_RETEST_WINDOW = 20

# ---------------------------------------------------------------------------
# momentum — the log-return momentum family
# ---------------------------------------------------------------------------
# Value axis: the LOG-RETURN ln(1 + momentum) of analysis.mov_ave_momentum
# (the mov_ave_spread momentum step) — the log transform maps the
# bounded-below (-100%) / unbounded-above ROC to a symmetric additive
# space where per-code percentile bars adapt cleanly across codes and
# volatility regimes. Axes: the two FIXED anchors (5/20d) + the three
# VOL-ADAPTIVE lookbacks (short/mid/long — themselves self-adjusted per
# (code, regime) by the momentum step). Bars are PER-CODE ADAPTIVE
# percentile quantiles over the trailing window (the multi-level
# threshold grid: the tail pcts are the nested carving 3% > 2% > 1% —
# a deep breach counts once, at its deepest claim); the confidence
# depth is normalized by the axis's OWN trailing sigma (self-adaptive
# across axes — a 5d and a 100d axis breach compare in sigma units).
MOMENTUM_AXES = ("5days", "20days", "short", "mid", "long")
MOMENTUM_TAIL_PCTS = (1, 2, 3)
MOMENTUM_BAR_WINDOW_DAYS = 2520   # trailing 10y
MOMENTUM_BAR_MIN_PERIODS = 252

# ---------------------------------------------------------------------------
# options_wall — the VRP-gated OI-wall family
# ---------------------------------------------------------------------------
# The breach width was a candidate grid {(0.25, 0.10), 2026-10-19} until
# the sparsity study COLLAPSED it (docs/
# options_wall_sparsity_study_2026-10-19.md): the wall-distance
# distribution is lumpy (p1 -0.30% -> p5 +4.90%) and the dominant
# wall's outer edge sits median ~12% from spot, so breach-day counts
# were IDENTICAL across widths (put 41/41/37, call 15/15/14 over
# {0.05, 0.10, 0.25}) — the width axis is not a coverage lever. The
# single shallowest measured width stands. (The sub_type NAME's 025 is
# historical label vocabulary only — the bar lives in bar_def.)
OW_BREACH_WIDTH_PCTS = (0.10,)
# the put-side VRP gate stays THE gate (put breaches never emit
# ungated — the _rej twin records the fail population). The bar
# LOOSENED twice on measured steps: 0.80 -> 0.70 (2026-10-19, the
# gated population was EMPTY at the 80th) -> 0.60 (the same-day
# sparsity study: p70 kept only 9/41 breach days — breach days' own
# vrp_ratio runs LOWER than typical days, realized reprices faster
# than implied — and p60 adds one event with the pooled edge intact
# +4.04%; p50 halves it, do not go below 0.60 without new evidence)
OW_VRP_PCTL_MIN = 0.60          # implied vol30 in its trailing top 40% vs realized
OW_VRP_REALIZED_WINDOW = 20     # the realized-vol leg (rolling σ of spot returns)
OW_VRP_PCTL_WINDOW = 252        # the VRP ratio's trailing percentile window
# the VRP bar's WARMUP (the sparsity study's main lever): the
# min_periods=252 window erased whole codes' breach history — 000016's
# 10-of-11 put breach days fell in the NaN-bar warmup and its put side
# was structurally empty. 120 and 60 measured IDENTICALLY (the rescued
# 000016 population: n=6 +0.73% hit 83% — a passing buy cell; the
# gated put pool 9 -> 15) — 120 is the more conservative warmup.
OW_VRP_PCTL_MIN_PERIODS = 120
OW_REENTRY_EXIT_DAYS = 0        # strict consecutive-day episodes

# ---------------------------------------------------------------------------
# options_vix — the vol-spike-in-fear-regime family
# ---------------------------------------------------------------------------
# The corr axis is the PUBLISHED series (analysis.
# options_vol_index_vs_spot_price_corr corr_20d — Pearson of daily spot
# log-return vs vol-index log-change over the trailing 20 joint-valid
# sessions; a 5-session stride grid through history + the daily tail),
# linearly interpolated per code onto every session IN-ENGINE — never
# stored back to the DB. The stored grid never feeds a day-over-day
# crossing directly.
OVIX_CORR_BAR = -0.75           # the deep-fear corr20 tail; LOOSENED 2026-10-19
                                # from -0.80 (user-directed) — the measured
                                # ovix_spike_wide coverage play (2026-10-16
                                # study: pooled n=21 dir_ave +1.17% positive)
                                # and the 000852 Feb-2024 V-spike crisis whose
                                # interp corr bottomed -0.74, just past the old bar
OVIX_CORR_WINDOW = 20           # the published corr_20d session window
OVIX_SPIKE_SLOPE = 0.10         # 5d vol slope > +10% (the panic spike)
OVIX_HIVOL_Z = 1.0              # the vol-level z252 leg of the interaction
OVIX_UNWIND_CORR = -0.50        # the sell's corr normalization bar
OVIX_UNWIND_WITNESS = 40        # sessions of deep-fear witness the sell requires
OVIX_Z_WINDOW = 252
OVIX_SLOPE_WINDOWS = (3, 5)
OVIX_REENTRY_EXIT_DAYS = 8      # crisis regimes fire daily; dedup at the regime scale
# ovix_panic_peak — the vol30-value-space PEAK leg (2026-10-15): vol
# escalates past its prior 120-session max by >= 5% while slope5 is
# still > +10% AND spot sits below its 5-sessions-ago close (downside
# fear, not upside euphoria). Measured (options index universe,
# EpisodeDetector K=8 + the plain gate): fires a FRESH episode at the
# crisis's new extreme — 000852/000300 2024-02-05 (the 000852 Feb-2024
# crisis the corr axis never reached: its interp corr bottomed -0.74 vs
# the -0.80 bar) — pooled n=14 dir_ave +3.55% hit 86%; per-code
# 000852 n=5 +4.85% @80, 000300 n=4 +2.32% @75.
OVIX_PEAK_ATH_WINDOW = 120      # the escalation lookback (prior max)
OVIX_PEAK_ATH_MARGIN = 0.05     # the meaningful-new-extreme margin
OVIX_PEAK_DN_WINDOW = 5         # the downside leg's slope-matched window

# ---------------------------------------------------------------------------
# rf_break — the roof/floor breakout family (2026-10-16)
# ---------------------------------------------------------------------------
# The breakout bar is STRUCTURAL (the prior day's roof/floor level from
# analysis.mov_ave_spreads_roof_floor_estimates), not a percentile
# tail: the 2024-09-30 / 2026-10-15 studies showed the per-code tail
# bars and the (trend, regime) cell grid starving exactly at the
# extreme corners where significant highs/lows land, while the
# options-wall family's FIXED 0.25% wall bar caught the same days. The
# trigger day's own level never sets its own bar (the level is shifted
# one row). NO cross-window carving — each (method, window) breach is
# that sub type's own population (the windows are different claim
# strengths; the carve-out variant starved the mid windows' cells).
# Methods: donchian (the window's raw max intraday high / min low,
# method 1) and median (the NaN-skipping median of the five estimate
# methods per (date, period) — the cross-method CONSENSUS level,
# method 5).
RF_BREAK_WINDOWS = (60, 120, 252, 504)
# the PERSISTENCE + TREND confirmation (2026-11-18, user-directed
# "update the roof/floor break to as multiple days remained exceeded
# the bands and the upward/downward trend maintained"): the break
# trigger is no longer the episode-first CROSS — the close must have
# REMAINED beyond the band for RF_BREAK_PERSIST_DAYS CONSECUTIVE
# trading days (the signal day = the confirmation day the run reaches
# the Nth day; the episode K-absorb still dedupes re-qualifications),
# AND the code's own trend state must agree with the break direction
# at that day: roof legs fire only on rise/top (the upward structure
# maintained), floor legs only on fall/bottom (downward maintained).
# The candidate's own day condition (the deep k bar / the bounce's
# wick-intact guard) rides on the confirmation day as before.
RF_BREAK_PERSIST_DAYS = 3
# the direction-matched trend gates (static.label_dim 'trend' codes):
# roof = the upward states, floor = the downward states
RF_BREAK_TREND_GATE = {"roof": (0, 2), "floor": (1, 3)}
# the ROOF GAP GUARD (2026-11-18, user-directed "stop rf break signal
# if one day rise/drop is too large that the day opportunity is
# lost"; temp_scripts/rf_gap_guard_study.py): a roof_deep trigger is
# STOPPED when the max ONE-DAY rise over the confirmation window (the
# last RF_BREAK_PERSIST_DAYS traded days) reaches this bar — the move
# came from a single spent jump, the day's opportunity is gone.
# Measured on the shipped persistence+trend population: trigger-day
# rises <= 7% all measure +1.45..+2.72% blend, the >= 7% class
# measures -1.41% @32.2% hit (run-move bar 7 drops 974 such triggers,
# the kept population +2.41% vs pool +2.19%). ROOF-ONLY by evidence:
# the floor side measures the EXACT INVERSE — big-drop days are the
# capitulation washout's edge, monotone up (5-7% drops +5.22 @88.8%,
# >7% +6.84 @98.2% hit) and every exclusion bar makes the floor
# worse (kept +2.5..+3.0 vs dropped +5.1..+8.0) — excluding drops
# would amputate the floor_deep/floor_bounce class the depth-split
# study graduated. Do not symmetrize this guard without new
# measurements.
RF_BREAK_GAP_BAR_PCT = 7.0
# (label infix, static.label_dim 'roof_floor_method' code) — the infix
# joins the sub_type label: rf{W}_{side} donchian, rf{W}_med_{side}
# median
RF_BREAK_METHODS = (("", 1), ("_med", 5))
# the DEEP-tier breach bars (2026-10-26, the depth-split study's
# graduates — temp_scripts/rf_depth_split_study.py): the deep legs as
# their own sub types, BOTH action BUY, the k bar self-adaptive per
# cell from these grids (the ma_cross gdepth precedent). roof_deep =
# the depth-gated continuation beyond the prior day's roof (the
# monotone-UP gradient: k 1-2% measures ~2x the catch-all's forward
# blend); floor_deep = the capitulation V-bottom below the prior
# day's floor (the deeper the breakdown the harder the forward
# bounce — the study REVERSED the hypothesized deep-floor sell; k 3-5%
# carries the washout population). Pct beyond the level, same unit as
# the breach depth.
RF_ROOF_DEEP_BARS = (1.0, 2.0, 3.0)
RF_FLOOR_DEEP_BARS = (2.0, 3.0, 5.0)
# the ROOF SIDE-CONFIDENCE SCALE (2026-11-18, the floor-bias study's
# product step — user-directed "roof break signals are reduced unless
# very confident"; temp_scripts/rf_roof_scale_study.py + docs/
# rf_floor_bias_retest_squeeze_study_2026-11-18.md): the H1
# matched-depth floor bias (floor/roof 1.24-1.35x at every band, year
# majority 7/7 vs 3/6) implemented as the roof_deep legs' confidence
# reciprocal — every roof_deep trigger rides x0.78 UNLESS its breach
# is VERY CONFIDENT: inside the measured strong zone [2, 5]% beyond
# the roof (both studies' sweet band: matched-depth +1.66/+2.06 vs the
# shallow (1,2] +0.50/+1.25; the >5% blow-off is mixed across cuts —
# donchian plain pool -2.08 @22% hit — so it stays at the REDUCED
# scale too, honest to the conflict). Per-trigger on the history rows
# (the breach pct is the trigger's own value), POSITIVE trading rows
# only; the floor legs stay 1.0 — the bias lives on the roof side.
# Alignment measured: C2 lift 1.596 > the no-scale baseline 1.593,
# wasted confidence mass 0.330 -> 0.327; the rejected alternatives:
# flat-only (order-blind, lift unchanged), the 0.5 blow-off tier
# (measured WORSE than baseline on the cell winners), the cell-t leg
# (+0.008 lift — not worth the complexity).
RF_ROOF_CONF_SCALE = 0.78
RF_ROOF_CONF_ZONE = (2.0, 5.0)

# ---------------------------------------------------------------------------
# SHARED VARIANT AXES — the PE-conditioning + OHLCV-boost gates (2026-10-26)
# ---------------------------------------------------------------------------
# The engines' shared boosted-variant vocabulary (the engines/_pe_boost
# and engines/_ohlcv_boost packages over engines/_variant_base.py):
# the is_pe_boosted / is_ohlcv_boosted PK axes' population gates. A
# variant is a SEPARATE row set from the plain one, judged independently
# by the same measured gate — a variant that cannot clear the bar emits
# nothing (the negative-optimization self-prune). The rebound family
# shipped the first PE variants with these exact constants (2026-10-26,
# the ma-spread rebound study's TP1/TP2 cross tables); they moved here
# verbatim when the axes went shared (rf_break floor legs / bollinger
# turnover opt-ins) — the REBOUND_PE_* names stay as aliases for the
# study scripts.
PE_MIN_PERIODS = 252
# the PE gates: the capitulation class needs a PE EXTREME (cheap OR rich
# tail — the middle-PE capitulation is the dead zone); the
# outside-cheap class (stalled rebounds / reclaims) only holds at
# not-cheap PE
PE_GATE_EXTREMES = (0.4, 0.6)   # cheap <= 0.4 or rich >= 0.6
PE_GATE_NOT_CHEAP = 0.2
# the OHLCV-boost gate: the day's turnover-climax grade (amount /
# 252d-MA bucket, fetch/inputs._shared.finalize_input_frame) at least
# HEAVY (>= 1.5x normal turnover; 2 = the 2.5x climax grade) — the
# volume-confirmation literature as a variant population (never a gate
# on the plain rows: invariant 12's trust-measurement unchanged)
OHLCV_BOOST_MIN_AMT_CODE = 1

# ---------------------------------------------------------------------------
# rebound — the drop→rebound→resolution family (2026-10-26, user-directed)
# ---------------------------------------------------------------------------
# The ma-spread rebound study's graduates
# (temp_scripts/ma_spread_rebound_study.py +
# docs/ma_spread_rebound_study_2026-10-26.md) as rule cells. A big drop
# (close >= the depth bar below the trailing-Wd running max of close,
# SHIFTED one row) activates an episode; the running trough L and the
# rebound peak P track it; the causal RESOLUTIONS are the sub types:
#   capit    BUY   close < L — the capitulation trough-break (the
#                  study's strongest fwd20 population after big drops;
#                  the PE barbell: cheap strongest, rich delayed-but-
#                  real, middle dead)
#   fail     SELL  close < P x (1 - REBOUND_ROLL) with the recovery
#                  ratio R = (P - L) / (H - L) in
#                  [REBOUND_FAIL_R_LO, 1.0) — the stall just below the
#                  last high (the refined further-drop population,
#                  exit timing for longs)
#   reclaim  BUY   close > H — the full reclaim (the next rebound
#                  measures the strongest; the study's H2 graduate)
# Each sub type emits PLAIN and PE-conditioned cells (the
# is_pe_boosted PK axis): the PE gate is the code's own trailing
# PE-PERCENTILE rank (today's PE vs the code's own prior PE history,
# min REBOUND_PE_MIN_PERIODS observations, strictly before t — no
# look-ahead; stats.index_valuation.pe joined at the fetch).
REBOUND_WINDOWS = (60, 252)
# the "big drop" activation bars as CANDIDATES (deepest first — the
# nested-carve/tie convention): the D10 study buckets sharpened without
# sign changes, so the cell gate self-picks per (code, trend)
REBOUND_DEPTHS = (0.10, 0.05)
REBOUND_ROLL = 0.03          # the rollover bar: 3% off the rebound peak
REBOUND_MIN_RB = 0.02        # a >=2% rally counts as a rebound leg
REBOUND_FAIL_R_LO = 0.90     # the failed-reclaim recovery band's floor
# the confidence depth normalizers: pct units per 1.0 depth (the rf 2%
# unit for the pct-spread kinds; the fail band's 5 R-points per unit)
REBOUND_DEPTH_UNIT_PCT = 2.0
REBOUND_DEPTH_UNIT_R = 5.0
REBOUND_PE_MIN_PERIODS = PE_MIN_PERIODS
# the PE gates (the study's TP1/TP2 cross tables — the SHARED variant
# constants above): the capitulation needs a PE EXTREME (cheap OR rich
# tail — the middle-PE capitulation is the dead zone); the fail SELL
# and the reclaim BUY only exist OUTSIDE cheap PE (stalled rebounds
# recover at cheap valuations; reclaims never fire there in the study).
REBOUND_PE_EXTREMES = PE_GATE_EXTREMES   # cheap <= 0.4 or rich >= 0.6
REBOUND_PE_NOT_CHEAP = PE_GATE_NOT_CHEAP

# ---------------------------------------------------------------------------
# macd — the classic crossover family (2026-10-26)
# ---------------------------------------------------------------------------
# The typical-EMA study's product (user-directed "study what most
# typical ema is, eg used 6d 12d 26d, etc, and implement it to replace
# the nearby ema period if any"): the most typical EMA usage is the
# classic MACD set 12/26/9 (Gerald Appel's original; the industry
# default on every charting platform), and the tech_stats tables'
# nearby non-standard span 10 became ema12 + ema26 the same day. The
# family's value source READS those precomputed columns (LEFT JOINed
# stats.{etf,index,stock}_tech_stats — the strategy-tier MacdAlgo's
# source verbatim, never a self-customized EMA recompute) and
# assembles the classic construction: MACD line = ema12 - ema26,
# signal line = EMA9 of the MACD line (the one inline EMA — an EMA of
# the MACD line has no precomputed column), histogram = MACD -
# signal. The trigger is the classic signal-line CROSSOVER
# (an edge — one episode per cross run, K-absorbed): cross-up BUY /
# cross-down SELL (exit timing — the equity asymmetry).
MACD_EMA_SHORT = 12           # the classic fast EMA
MACD_EMA_LONG = 26            # the classic slow EMA
MACD_EMA_SIGNAL = 9           # the signal line: EMA of the MACD line
# the confidence depth normalizer's trailing window — the histogram's
# own trailing sigma (pct of close), the momentum bar convention
# (trailing 10y, one-row-shifted — no look-ahead)
MACD_SIGMA_WINDOW = 2520
MACD_SIGMA_MIN_PERIODS = 252

# ---------------------------------------------------------------------------
# crowdedness — the pool-level crowding tail family (2026-11-16)
# ---------------------------------------------------------------------------
# The market crowdedness composite as rule cells ON THE INDEX ITSELF
# (user-directed: "the buy/sell decisions are on the index/industry,
# not on individual stocks, and the crowdedness stats are for
# assistant info, so that buy low sell high on index"). TWO HOT-SET
# BASES x two score axes x two RECENT-EXTREME states (the v3
# action-logic refactor, 2026-11-16, user-directed "no long period
# percentiles, but should consider recent crowdedness and underlying
# curve ups and downs" — the v2 trailing-10y quantile-tail triggers
# measured out; studies temp_scripts/crowd_action_study{,2,3}.py):
#   drain  BUY   the crowd at its trailing-window LOW while the index
#               ROSE over its own trailing window — the crowd drained
#               while price rose: the move is not overcrowded
#               (+0.39/+0.52/+0.62/+0.63% forward blend on the four
#               bases at the 60/10 windows, all clearing the 0.25%
#               buy bar);
#   pilein SELL  the crowd at its trailing-window HIGH while the
#               index FELL — distribution churn in a decline, exit
#               timing (-0.60% raw on the raw score base; the ma5
#               bases' ungated sells sit at ~0 and their cells are
#               expected to measure out on evidence). The hot-tech
#               confirmation gate measured formulation-dependent (it
#               helped the 20-row pile-in but flipped the 60-row one)
#               — the honest negative stands, not shipped.
# roll_* reads the DAILY-ROLLING hot set (analysis.market_crowdedness
# — re-ranked every date), year_* the THIS-YEAR pinned hot set
# (analysis.market_crowdedness_year joined on hot_year = the date's
# own calendar year — each year's frozen roster chained across
# years). Within each base: _score_* the RAW composite (the
# 0.30/0.30/0.25/0.15 blend of the four pillar percentiles), _ma5_*
# its 5-pool-date moving average (the pipeline's ONLINE read). The
# confidence depth is the breach of the PRIOR window extreme in the
# axis's OWN trailing-window sigma. Data-driven universe: the codes
# with crowdedness rows at the sec_type (index only — etf/stock
# skip).
CROWD_AXES = (
    # (axis id, frame column, sub-type prefix)
    ("roll_score", "crowdedness_score", "crowd_roll_score"),
    ("roll_ma5", "crowdedness_score_ma5", "crowd_roll_ma5"),
    ("year_score", "crowdedness_score_year", "crowd_year_score"),
    ("year_ma5", "crowdedness_score_ma5_year", "crowd_year_ma5"),
)
# the recent-extreme state window: the crowd at its trailing 60-row
# low/high (the separating window in study 2 — the 20-row pile-in is
# unfavorable while the 60-row one carries the sell edge; the drain
# is positive at both, the 60d uniformly stronger per event)
CROWD_STATE_WINDOW = 60
# the state windows' min_periods: SPARSE-CROWD TOLERANCE (the v4 fix,
# 2026-11-16 — the crowdedness build leaves gap days, and a full-60
# requirement blacked out whole stretches, e.g. 2026-10); 20 non-null
# readings in the window suffice
CROWD_STATE_MIN_PERIODS = 20
# the underlying direction window: the index's own trailing 10-row
# return gates the side (drain needs it UP, pilein DOWN — ret10
# separated cleanly where ret5 did not)
CROWD_TREND_WINDOW = 10

# ---------------------------------------------------------------------------
# crowdedness v4 additions — the turning-date catch (2026-11-16,
# user-directed: 2020-05-29 / 2022-10-26 / 2025-06-03 / 2026-10-30 must
# fire BUYs and 2024-11-11 / 2026-06-24 SELLS; studies
# temp_scripts/crowd_action_study4..7 + crowd_date_diagnosis)
# ---------------------------------------------------------------------------
# drain_floor BUY (crowd_roll/year_score_drain_floor): the crowd
# composite at its trailing-250-row BOTTOM (pos <= 0.10) while the
# index ticks up over 5 rows — the year-scale crowd floor with the
# first up-tick (the 2020-05-29 / 2025-06-03 signature; 000001's own
# episodes +0.50% / the year axis +0.19%). The family-scoped LOOSE
# gate (only a negative measured mean rejected — the hedge_pairs
# precedent, run_cells gate_min/pooled_dir_ave_min overrides): the
# pooled means sit below the global 0.25% buy bar.
CROWD_FLOOR_WINDOW = 250
CROWD_FLOOR_MIN_PERIODS = 20
CROWD_FLOOR_POS_CUT = 0.10
CROWD_FLOOR_TREND_WINDOW = 5
# tech_washout BUY (crowd_tech_washout): the hot set's median
# px-vs-MA60 percentile UNDER WATER — the falling-knife capitulation
# catch, any direction (+0.92% forward blend pooled, hit 61%). Two
# arms OR'd: the fresh-depth-extreme arm (<= 0.10 at a fresh 20-row
# low of the percentile with volume picking up — the 2026-10-30
# signature) and the amount-climax arm (<= 0.20 at amt >= 0.80 — the
# 2022-10-26 signature: crowd under water + 放量 climax).
CROWD_HOT_PX60_DEEP = 0.10
CROWD_HOT_PX60_WIDE = 0.20
CROWD_HOT_AMT_MIN = 0.60
CROWD_HOT_AMT_CLIMAX = 0.80
CROWD_HOT_FRESH_WINDOW = 20
# tech_euphoria / tech_euphoria_div SELL: the crowd ma5 at its 60-row
# high or within 10% of its trailing-year high while the hot set's
# px-vs-MA20 percentile >= 0.85 — the blow-off stretch (2026-06-24);
# the _div arm adds the crowd composite ALREADY turning down
# (score_chg5 < 0 — the price/crowd divergence, the 2024-11-11
# signature; 000001's own episodes -0.70% raw = favorable exit
# timing). Sells are not pooled-gated — the per-cell gate judges.
CROWD_HOT_PX20_STRETCH = 0.85
CROWD_EUPHORIA_YEAR_TOP = 0.90

# ---------------------------------------------------------------------------
# ohlcv boost — the turnover-climax axis (2026-10-16)
# ---------------------------------------------------------------------------
# The day-0 amount axis: trading_amount / its own trading_amt_ma252,
# bucketed into the int8 climax code (0 normal / 1 heavy / 2 climax).
# The volume/turnover-climax literature (buying climax at blow-off
# tops, capitulation volume at lows) as a TRUST-WEIGHTED boost axis —
# never a gate (the boost invariant). Source: the sec_type's raw
# amount table x analysis.mov_ave_trading_amt.trading_amt_ma252 (the
# amt columns' home since the 2026-11-08 detail split).
AMT_CLIMAX_HEAVY = 1.5       # ratio >= 1.5x the 252d turnover average
AMT_CLIMAX_EXTREME = 2.5     # ratio >= 2.5x — the climax grade

# ---------------------------------------------------------------------------
# options_vix — the volatility-expansion (ATR) breakout leg (2026-10-16)
# ---------------------------------------------------------------------------
# ovix_atr_break BUY: the spot day-return in close-to-close ATR units
# beyond the k bar while the vol index slope5 fires — the 2026-10-15
# grind-down class (fast vol repricing from a LOW base, where the corr
# leg (-0.75) and the vol-ATH leg (+5% over the 120d max) both stay
# unmet). The ATR is close-to-close (analysis.options_spot_daily has no
# OHLC); k is SELF-ADAPTIVE per cell from the candidate grid. The
# LOOSENED 2026-10-19 grid adds k=1.5 — the shallowest candidate the
# gate + pooled tier still judge on evidence (the measured 2026-10-15
# class fired at -2.51 ATR, so 1.5 covers the milder expansions).
OVIX_ATR_WINDOW = 20         # the |ret| mean window (the ATR analog)
OVIX_ATR_KS = (1.5, 2.0, 2.5, 3.0)

# ---------------------------------------------------------------------------
# ma_cross — the market-level breadth rules (2026-10-16)
# ---------------------------------------------------------------------------
# Zweig Breadth Thrust (BUY): the 10d EMA of adv/(adv+dec) over the
# sec_type's own universe rises from below 0.40 to above 0.615 within
# 10 sessions — the rare thrust that has historically marked major
# bottoms (2024-09-24/26 class). 9:1 up/down days: adv >= 9x dec (BUY)
# / dec >= 9x adv (SELL, exit timing). Market-level states joined per
# date onto every code's frame; each code's cell measures its own
# forward blend of the same market day.
BREADTH_EMA_SPAN = 10
BREADTH_THRUST_FROM = 0.40
BREADTH_THRUST_TO = 0.615
BREADTH_THRUST_WITHIN = 10   # sessions the from->to crossing may span
BREADTH_MIN_CODES = 50       # the day's adv+dec floor for a valid state
BREADTH_9TO1_RATIO = 9.0

# ---------------------------------------------------------------------------
# hedge_pairs — the negative-correlation pair family (fresh 2026-10-24)
# ---------------------------------------------------------------------------
# THE TYPICAL SOLUTION on the trio structure: TWO negatively-correlated
# leg curves (the offset-opposite industry composites) + ONE broad
# market curve (000300). The signal is the classic co-wash: when ALL
# THREE curves sit in their own RSI capitulation tails the same day
# (the market-wide wash), BUY the inverse-vol long-long pair — the
# negative covariance is the hedge that makes the rebound's drawdown
# shallower than either leg's own (the audited max-drawdown-reduction
# benefit in history_portfolio_signal_performance). The mirror SELL
# (all three at their RSI exhaustion tails — the blow-off) is
# implemented and gate-checked as the equity-asymmetry control: sells
# are exit timing (bar 0), and the recorded pair-level finding says
# coordinated tops CONTINUE — expect the mirror to measure thin.
#
# THE SPREAD SUB (hp_entry_spread, 2026-10-25, user-directed "one buy
# one sell by the spread between two negative corr curves,
# disregarding the benchmark curve"; study temp_scripts/
# spread_pair_study.py): the pair's long-short SPREAD curve
# (sr = w_a*r_a - w_b*r_b compounded over the same lagged inverse-vol
# weights, leg A long / leg B short, NO market curve) in its own RSI
# bottom tail vs its own adaptive percentile bar — the classic pairs
# CONVERGENCE trade: BUY the laggard leg A, SELL the leader leg B.
# The response axis is the spread value's forward blend. It shares
# the grid (HP_LEG_RSI_WINDOWS x HP_LEG_TAIL_PCTS), the frequency
# floor and the loose gate with the trio; its measured record: the
# raw population is NEGATIVE (the 2026-10-20 ratio-z negative
# reproduces on the RSI axis), the edge lives in the per-pair winners
# (pooled +0.55% t=4.70 hit 61% 5/6 years over the study's 25/48
# winner pairs at the 0.25% bar). The top-tail CONTINUATION (buy the
# leader, +0.46% t=6.15 6/6 yrs over its winners) is the honest
# positive recorded for a future sub; the top-tail convergence MIRROR
# (hp_exit_spread) is the engine's measured asymmetry check, rows
# discarded.
#
# The pair universe is ALL INDUSTRY PAIRS (2026-11-07, user-directed
# "for hedge pairs add all industries (would have (n ** 2) / 2 pairs
# of n industries)"): every unordered pair of the pool-'all' industry
# composites (stats.industry_basic_stats, mean_close rows), n industries
# -> n(n-1)/2 pairs (106 -> 5,565). The scored-disjoint era (trailing
# opposite score above the retired HP_MIN_PAIR_SCORE floor, greedy
# one-pair-per-industry) is retired — each pair's FRESHEST offsets
# reading (pool 'all', interval 20) rides the pair as METADATA
# (score/rho, null where the offsets carry no reading), never a filter,
# and the pinned showcase pair stays the universe's FIRST entry (the
# Hedge Pairs page's default picks). The negative-correlation story
# the gate self-picks on evidence: a positively-correlated pair's
# washes measure thin and its cells measured-out on their own.
HP_MARKET_CODE = "000300"        # the broad-market curve (witness only)
HP_OFFSETS_TABLE = "analysis_composites.industry_corr_benchmark_offsets"
HP_OFFSETS_POOL = 3              # pool_size 'all' (static.label_dim)
HP_OFFSETS_INTERVAL = 20
# the PINNED showcase pair — the Hedge Pairs page's default picks
# (红利 vs 科技): always the universe's first entry (its legs' closes
# and the trio gauges are computed the same as every other pair; the
# score/rho ride rule_params as nulls when the offsets have none)
HP_SHOWCASE_PAIR = ("DIV_GENERAL", "TECH_GENERAL")
# the pair-frame CHUNK (2026-11-07, the all-industries scale): the
# universe's pairs are measured in chunks of this many (each chunk one
# self-contained mini-run of the proven per-pair machinery — build +
# value/spread/trio attaches + the subs' run_cells — so the ~5.5k-pair
# frame never materializes whole: 500 pairs x ~1.7k industry dates x
# the gauge columns is ~2-3GB of GPU, vs ~15-20GB for the whole
# universe at once). Every step is per-pair or per-(pair, date) — the
# chunk partition changes nothing per pair; the ONE cross-pair
# coupling, the pooled evidence tier, judges each chunk's own
# (sub_type, action) population (hundreds of pairs -> thousands of
# triggers per pool — statistically the full-universe verdict).
HP_PAIR_CHUNK = 500
# the legs' gauge — the mov_rsi family's conventions verbatim: Wilder
# RSI window 14 (the classic), per-curve adaptive percentile bars
# (trailing 10y, one-row-shifted — no look-ahead), the tail grid.
# The GRID is the trio's candidate set the measured gate self-picks
# from per pair (the per-cell winner's tail rides rule_params.
# bar_def.tail_pct): WIDENED 2026-10-25 (user-directed "tails 1/2/3%
# is too strict, portfolio can self pick up rsi as well"), then again
# the same day (user-directed "the signals are too rare, loosen it to
# at least once per year") — 15/20 joined (their pooled evidence
# clears the bar; 25/30 measured out at +0.24%/+0.14% — the honest
# negative stands), the candidates became AT-LEAST populations (a
# deeper wash also satisfies a shallower bar, so a shallow winner
# fires its deeper days too — the carve would have dropped a pair's
# deepest washes from its own cell), and the per-cell winner is the
# FREQUENCY-FLOOR policy below.
HP_LEG_RSI_WINDOW = 14
# the trio's RSI WINDOW GRID (2026-10-25, user-directed "also add rsi10
# as trigger as well" then "ensure rsi10 be shown up"): the candidates
# span (window x tail) — Wilder RSI(w) per curve vs its own adaptive
# tail bars — and the measured gate + frequency floor self-pick the
# winner per pair. The window-major ORDER IS THE PREFERENCE: (10, 14)
# puts the FASTER RSI(10) first — the primary trigger wherever its
# candidate meets the floor (its pooled evidence measures as strong as
# the classic's: tail3 +2.38% t=12.5, 6/6 measurable years positive;
# temp_scripts/trio_window_study.py), RSI(14) the fallback for pairs
# RSI(10) cannot carry. The winner's window rides
# rule_params.bar_def.window (the UI's trio bar decoder renders it).
HP_LEG_RSI_WINDOWS = (10, 14)
HP_LEG_TAIL_PCTS = (1, 2, 3, 5, 10, 15, 20)
# the REGISTERED STANDALONE cells' grid (2026-10-25, user-directed "the
# signals must register and retrieve under signal rules, not directly
# from analysis, so make sure register for is in portfolio signals"):
# the mov_rsi family's own window x tail vocabulary, measured on the
# trio's COMPONENT curves (the market + both legs, pooled both axes)
# and registered as REAL mov_rsi rule rows with is_in_portfolio TRUE —
# the portfolio's signal_rule_ids carry them and the expanded panel
# retrieves them from signal_rules (the sourced layer, re-introduced).
# WIDENED 2026-10-26 (user-directed "the more pct signals are
# dedicated to hedge pair portfolio, write to generate the hedge pair
# dedicated rsi"), then TRIMMED the same day (user-directed "remove
# 15% and 20% rsi, only keep to up to 10%"): the dedicated tier spans
# 1/2/3/5/10 — the 15/20 labels came back out of all three mirrors
# and the live label_dim, the comp frame keeps building its bars over
# the trio's full grid (the portfolio candidates' own vocabulary)
HP_STANDALONE_RSI_WINDOWS = (14, 10, 6)
HP_STANDALONE_TAIL_PCTS = (1, 2, 3, 5, 10)
HP_LEG_BAR_WINDOW_DAYS = 2520
HP_LEG_BAR_MIN_PERIODS = 252
# the hedge cells' FREQUENCY FLOOR (2026-10-25, user-directed "the
# signals are too rare, loosen it to at least once per year", then the
# same day EVENING "portfolio event should be at least once per year"
# — the PER-YEAR COVERAGE semantics): the per-cell winner is the
# DEEPEST gate-passing tail whose episode-first triggers cover EVERY
# ELIGIBLE CALENDAR YEAR (>= this floor in each year past the
# trailing-bar warmup — the year containing the code's first ~400
# calendar days can never qualify; COMPLETE years only, the running
# year exempt until it ends). The prior horizon-AVERAGE semantics
# (n/yr over the whole span) retired the same day: it let a pair's
# events cluster in the wash years while whole calendar years stayed
# empty — 21/44 hp_entry_spread winners carried an empty year, and
# mid-April 2024's market-wide spread washes (t15/t20 depth) fired on
# almost no pair (diag_spread_20240418.py). The best-dir_ave winner
# stays the fallback when no tail meets the floor (honest: its
# shallower tails measured out). Measured studies:
# temp_scripts/trio_freq_study.py (the original average floor),
# temp_scripts/spread_peryear_study.py (the per-year floor — all
# three hedge subs' pooled verdicts PASS: entry +0.20% t=3.06 5/6y,
# exit +0.20% t=3.41 6/6y, trio +0.94% t=8.43).
HP_MIN_EVENTS_PER_YEAR = 1.0
# the trio cell's LOOSE GATE (2026-10-25, user-directed "loosen the
# gate, only obviously bad signals should get rejected"): the family's
# OWN evidence bars — a candidate is measured-out ONLY when its
# measured forward mean is NEGATIVE (any non-negative edge trades).
# The global GATE_DIR_AVE_MIN / POOLED_DIR_AVE_MIN 0.25% bars stay for
# the six standalone families; the trio's bar rides
# rule_params.gate.min_pct, and the pooled verdict keeps its
# STATISTICS legs (t >= 1 + the expanding-year sign majority) with the
# mean bar loosened to "not negative" — an obviously bad POOL is still
# rejected outright
HP_GATE_DIR_AVE_MIN = {"buy": 0.0, "sell": 0.0}
HP_POOLED_DIR_AVE_MIN = 0.0
# the portfolio rules' NAMES in portfolio_signal_rules.rule_params
# (user-directed "rule param json should have a name, e.g., trio wash")
HP_PORTFOLIO_NAME = "trio wash"
HP_PORTFOLIO_NAME_SPREAD = "spread"
# the DEBT-mode pair rules' shared name (2026-11-30 — the yield-LEVEL
# refactor: the bond's valuation level + the stock-bond see-saw govern
# the pair; "debt wash" retired with the rally-only rule)
HP_PORTFOLIO_NAME_DEBT = "debt level"
# WHICH PORTFOLIO RULE each orchestrating sub writes (2026-10-25,
# user-directed "add portfolio_sub_type in portfolio_signal_rules, then
# migrate trio wash and spread to as portfolio_sub_type"): sub label ->
# (portfolio_sub_type label, its rule_params name). The split's identity
# axis — one portfolio_signal_rules row per (pair, portfolio sub); the
# registered mov_rsi cells (the is_in_portfolio TRUE tier) map INTO
# these rows through signal_rule_ids ONLY, never sitting in the
# portfolio signals themselves
HP_PORTFOLIO_SUB_TYPES: dict[str, tuple[str, str]] = {
    "hp_entry_trio": ("trio_wash", HP_PORTFOLIO_NAME),
    "hp_entry_spread": ("spread", HP_PORTFOLIO_NAME_SPREAD),
    "hp_exit_spread": ("spread", HP_PORTFOLIO_NAME_SPREAD),
    # the DEBT mode's TWO subs share ONE portfolio rule row (the spread
    # precedent — entry + exit on one row): the yield-level-governed
    # pair (2026-11-30)
    "hp_debt_wash": ("debt_wash", HP_PORTFOLIO_NAME_DEBT),
    "hp_debt_yield_high": ("debt_wash", HP_PORTFOLIO_NAME_DEBT),
}
# THE DEBT MODE (2026-11-29, user-directed "in Hedge Pairs signals, set
# up a new mode debt, in which yield curve and index curve and
# broadmarket curve three curves are present", the universe then fixed
# by "only study about broad market index such as 沪深300"): a SECOND
# pair universe inside the same hedge_pairs run — each broad-market
# FLAGSHIP index (stats.sec_index_tags.industry_id =
# 'benchmark_broadmarket': 上证指数 / 上证50 / 沪深300 / 科创50 / 创业板指 — a
# flagship without a PE source, 深证成指, drops out until one lands) x
# the YIELD LEGS below (HP_DEBT_YIELD_LEGS). It rides the same run (not
# a family of its own) because run_family rewrites
# portfolio_signal_rules per (sec_type, portfolio_type) — a separate
# run would wipe the industry pairs' rows.
HP_DEBT_MODE = True
HP_DEBT_FLAGSHIP_TAG = "benchmark_broadmarket"   # the equity-leg universe tag
HP_DEBT_CURVE = "cgb"            # the treasury curve key (static.debt_classification.code)
HP_DEBT_TENOR_COL = "cb_10y"     # stats.debt_treasury column — the premium's risk-free leg
HP_DEBT_TENOR = "10y"            # its display token (the pair-code suffix)
HP_DEBT_YIELD_LEG = f"{HP_DEBT_CURVE}_{HP_DEBT_TENOR}"   # 'cgb_10y': the benchmark leg
HP_DEBT_BOND_MATURITY = 10       # years — the par-bond maturity of the benchmark leg's price image
HP_DEBT_TRADING_DAYS = 252       # the carry leg's annualization (r = y/252/100 − D·Δy/100)
# THE RULE IS THE PAIR'S TWO LEGS (2026-11-29, user-directed "refactor the
# rule that there should be two legs"): the index leg (its own RSI
# capitulation tail — a stock oscillator is right for a stock leg) AND
# the yield leg (its own trend gauge below). The broad-market curve left
# the trigger and the witnesses (it stays in the INDUSTRY trio's rule).
# THE YIELD LEG'S TREND GAUGE (2026-11-29 — user-directed "restudy for
# bond yield what proper tech trend to use rather than rsi10 which is for
# stock" + "more study online how to measure short term bond price/yield";
# temp_scripts/hp_debt_leg_trend_study_2026-11-29.py): the YIELD LEVEL's
# z-score against its trailing HP_DEBT_YIELD_TREND_WINDOW-row mean —
# yz = (y − MA_N) / σ_N on the curve itself (carry-free, in σ units, the
# same scale on every leg). It REPLACES the price image's Wilder RSI(10)
# vs its adaptive top-tail bar: RSI on a total-return image is
# scale-free, folds carry in, and saturates — on the 1Y / NCD / T2-1Y
# legs it sat above 70 on 66–80% of days with its "top-5%" bar at 96–99,
# and it removed 2 of 103 index washes while calling a rally on 15–22%
# of days whose yields were HIGHER than 20 rows earlier.
# WHAT THE STUDY MEASURED (index washed = RSI(10) < own bottom-5% bar,
# episode-first K=5, pooled over the 4 flagships, the index leg's forward
# blend; ~110 candidate gauges incl. the online-research set — MACD on
# the yield, MA crosses, fixed-bp deviations, a compound long + short
# trend): the 20-row yield-vs-mean z is a bond trend gauge on 14/14 legs
# on BOTH sides (the bond's own forward blend: yields below their mean →
# +0.13…0.14% vs +0.09…0.11% above it) and the strongest fully robust
# separator of the equity wash (14/14 legs, 4/4 flagships, holding on
# RSI 10/14 x 5%/10% tails): the wash while the yield leg RALLIES reads
# +1.52% (yield ≥ 2σ below its mean, n=36, t 2.64, hit 61%, +6.0% at
# 60d), monotone down to −1.34% (hit 12%) while the yield leg SELLS OFF
# (yield ≥ 2σ ABOVE its mean, n=16) — the single-leg index wash reads
# +0.14% (t 0.6, no edge). The polarity is therefore the RALLY (the
# hedge already trending in its protective direction — a flight-to-quality
# wash under easing expectations), the OPPOSITE of the first build's
# "bond not collapsing" veto. WHY 20 ROWS AND NOT LONGER (the literature:
# Sihvonen 2024 Rev. Fin. "Yield Curve Momentum" — past-MONTH returns
# predict, strongest at short maturities, level-factor driven; Stein &
# Sunderam 2018 JF — past short-rate changes predict bond excess returns
# through policy gradualism; 华泰 利率趋势择时 — a short-cycle momentum
# leg; 国债期货量化系列 — MA + momentum indicators work on treasury
# futures): every ≤ 20-row gauge measured consistent (14/14 legs) and
# every ≥ 60-row one mean-reverts — the 20/60 MA cross is wrong-direction
# on 14/14 legs. The regime result those papers predict reproduces here:
# the gauge works while the 7D OMO rate is moving (the wash +2.2%, t 3.7,
# hit 70%) and has no edge on hold (n=4–14) — recorded as a study
# finding, NOT a trigger condition (the rule stays the two legs).
HP_DEBT_YIELD_TREND_WINDOW = 20  # rows — the yield's trailing mean / std window
# the RALLY bars in σ, DEEPEST FIRST — the engine's at-least ladder (the
# deepest bar whose episode-first population covers every eligible year
# at >= HP_MIN_EVENTS_PER_YEAR under the loose gate wins). The three the
# study measured on its monotone dose-response (+1.52% at 2σ → +0.84% at
# 1.5σ → +0.54% at 1σ); the 0.5 rung (+0.29%, t 0.9) is NOT offered.
HP_DEBT_YIELD_RALLY_ZS: tuple[float, ...] = (2.0, 1.5, 1.0)
# THE INDEX LEG'S TAIL CAP — the debt candidates span only the family's
# tails up to this pct (the study's PRIMARY wash: RSI(10) below its own
# bottom-5% bar; the deeper 1/2/3% bars are the stricter at-least rungs
# of the same condition; the 10% tail was its robustness check). WHY A
# CAP (the first two-leg recalculation, temp_scripts/
# hp_debt_two_leg_force_run_2026-11-29.log + the replay
# hp_debt_engine_policy_diag_2026-11-29.py): with the family's full
# 1…20% ladder the yield-bar-first order held 54 of 56 pairs at the 2σ
# yield bar and paid the >= 1/yr floor by LOOSENING THE INDEX TAIL — 15%
# on 15 pairs, 20% on 4 — shallow "washes" the study never measured;
# pooled over the 56 cells that read +0.71% (t 5.9, n=656) but positive
# in only 3/6 years (2022 −0.03%, 2023 −0.02%), so the family's POOLED
# EVIDENCE TIER (a strict majority of measurable years) REJECTED the
# side — 0 cells, 0 events. Inside the studied range the floor is paid
# on the YIELD bar instead (22 pairs at 2σ, 31 at 1.5σ, 3 at 1σ; all 56
# pairs on a floor-meeting cell): +1.05%, t 8.4, n=565, 5/6 years — the
# gate's own verdict, never bypassed. (≤ 10% also passes, 4/6.)
HP_DEBT_INDEX_TAIL_MAX = 5
# =========================================================================
# THE YIELD-LEVEL REFACTOR (2026-11-30, user-directed "study Hedge Pairs
# debt, 2026-10-16 should have no signal, and study Stock-Bond See-Saw
# (股债跷跷板) for more info, and study Yield Streaks (band-break) (if
# approach to all year low, should consider sell), totally refactor that
# for bond yield curve, on low yield consider sell, high yield consider
# buy, totally refactor portfolio rules disregarding the current set up").
#
# THE 2026-10-16 ANATOMY (temp_scripts/hp_debt_20261016_probe_
# 2026-11-30): ONE pair fired, 000016~cgb_10y — the index RSI(10) 28.34
# vs its bottom-5% bar 28.56 (a hairline breach on a +0.1% pause day)
# while the 10Y yield sat at 1.648 = its 2026 year-to-date LOW, every
# ChinaBond curve x tenor in a LOW yield streak. The rally-only rule
# bought the index WITH THE BOND AS THE HEDGE at the bond's all-year
# HIGH price; the index fell 4% over the next 20 rows. The autumn-2026
# cluster was 57 events on the 56 pairs, the bench's four all at the
# year low (dlo 0.0) and all losers (-1.4 / -0.4 / -2.3 / -6.7%).
#
# THE PRINCIPLE (the user's): the bond yield curve's LEVEL decides the
# bond leg's stance — a LOW yield (the bond at its all-year high) is a
# SELL consideration, never a hedge to buy; a HIGH yield (the bond at
# its all-year low) is a BUY. The study (temp_scripts/
# hp_debt_level_seesaw_study_2026-11-30.py, the 4 flagships x 14 legs,
# point-in-time bands) measured it on the bond's OWN forward return by
# the yield's level state: at / near the year low 60d +0.58…0.60% (hit
# 81–83%, NEGATIVE in 2025) vs mid +1.06% (hit 94%) vs the year-high
# side +1.21…1.49% (hit 93–100%) — the weakest and the strongest of all
# states. An ABSOLUTE short does not pay in this sample (the bond still
# drifts up at the year low: a SELL-the-bond cell measures negative on
# 56/56 pairs, a SELL-the-index at its blow-off -1.04% unselected —
# hp_debt_rules_replay_2026-11-30.py section S), so "low yield → sell"
# ships as the pair's NO-BUY stance (the level veto), not a short rule.
#
# THE SEE-SAW (the study's second axis — analysis.debt_stock_bond_seesaw
# definitions: the rolling corr of the index's daily return with the
# yield leg's change): the rally-qualified wash splits on its sign —
# see-saw ON +1.42% (hit 58%) vs OFF -0.23% (2026: -2.19%, hit 10%);
# 2026 is the only year whose YTD see-saw is negative on all four
# flagships. The two conditions are independent (the level veto rescues
# 2026, the see-saw rescues 2022): together the kept population reads
# +2.25% (hit 68%) against +0.25% on the removed one.
HP_DEBT_LEVEL_WINDOW = 252          # rows — "the year": the trailing window of the low / high / band
# THE LEVEL VETO — "approaching the all-year low": the yield within x bp
# ABOVE its trailing HP_DEBT_LEVEL_WINDOW-row low. A LADDER strictest
# (widest zone) first — the engine's frequency-floor policy takes the
# widest zone that still fires >= 1/yr, relaxing to 5bp only where it
# must (never below: a 1bp rung let three autumn-2026 events back in —
# hp_debt_rules_replay4_2026-11-30.py). 10bp clears the whole autumn
# cluster on the 56 pairs at 15/56 floor-meeters; the ladder at 21/56
HP_DEBT_LEVEL_LOW_BPS: tuple[int, ...] = (10, 5)
# THE RALLY LADDER — the yield leg's trend rungs (the z the yield sat at
# or below against its trailing HP_DEBT_YIELD_TREND_WINDOW-row mean,
# deepest first) with None the loosest AT-LEAST rung: no rally condition
# (the wash under the level veto + the see-saw alone). The rally-
# qualified picks measure +3.15% (hit 74%) and the no-rally ones +1.00%
# (hit 63%) under the engine's own selection (hp_debt_rules_replay2_
# 2026-11-30.py section 1) — the floor policy keeps the stronger rung
# wherever it still fires once a year
HP_DEBT_RALLY_LADDER: tuple[float | None, ...] = (2.0, 1.5, 1.0, None)
# THE SEE-SAW ON — corr(index daily return, yield leg's change in bp)
# over the trailing HP_DEBT_SEESAW_WINDOW pair rows (>= half a window
# of pairs) above HP_DEBT_SEESAW_MIN_CORR. 120 rows: the regime estimate
# is the most stable of the card's three windows and splits the wash
# cleanest (5/6 years on its own under the engine's policy; the 20 / 60
# windows read the same sign separation)
HP_DEBT_SEESAW_WINDOW = 120
HP_DEBT_SEESAW_MIN_CORR = 0.0
# THE HIGH-YIELD TURN ("high yield → buy"): the point-in-time band is the
# pct / (100 - pct) percentiles of the trailing HP_DEBT_LEVEL_WINDOW
# rows SHIFTED one row (the Yield Streaks card's period-252 band without
# its within-month look-ahead); a HIGH streak = the yield above the band
# high; the TURN = the first row back inside after >= this many
# consecutive rows above. The turn, not the break: the break day itself
# measures NEGATIVE at the 20d blend (the yield keeps rising first —
# yield-curve momentum) while the turn reads +0.204% (hit 88%; 2022 and
# 2023 at 100%) against the bond's +0.10% unconditional — unselected,
# hp_debt_rules_replay2_2026-11-30.py section 4
HP_DEBT_LEVEL_BAND_PCT = 5
HP_DEBT_HIGH_STREAK_MIN_RUN = 5
# =========================================================================
# THE BOND'S SELL ZONE — THE LEVEL RE THINK (2026-11-30, user-directed
# "when local bond yield is low, should consider sell not buy, totally
# re-thinking the logic"). The axiom is the rule's structure now: the
# BOND leg's stance follows the yield's LEVEL, the INDEX leg follows its
# own wash. "Low" is the yield's POSITION in its trailing
# HP_DEBT_LEVEL_WINDOW-row range (the same window the Yield Streaks card
# bands — it adapts to the level regime; an absolute threshold would
# have called all of 2025–26 "low" while the bond still rose): at or
# below this fraction of the range the bond is a SELL — never bought as
# the wash's hedge; above it, it is bought as the hedge. So a wash event
# inside the zone is the stock-over-bond rotation (BUY index / SELL
# bond), outside it the hedged pair (BUY index / BUY bond).
#
# WHY (temp_scripts/hp_debt_level_matrix_study_2026-11-30.py — the 10Y x
# the 4 flagships; bond figures = what a HOLDER makes):
#   the production wash as first shipped bought the bond as its hedge
#   with the yield in the BOTTOM THIRD of its range on 66% of its events
#   (median position 25%) — and there the bond leg is worth least:
#   +0.05% / hit 60% at 20d (+0.83% / 84% at 60d) against +0.16…+0.21% /
#   hit 91…100% at the mid / high-zone washes. The index leg is the
#   opposite: +2.78% / hit 76% in the low zone against +0.80…+1.00%
#   elsewhere. Across all days the bond's forward return ranks with the
#   level at every horizon (60d +1.04% / 79% at the low end, +1.33% / 95%
#   mid, +1.59% / 98% at the high end; risk-adjusted 0.74 vs 1.77) —
#   the axiom holds as a RANKING. It does not hold as a short: the bond
#   still rises in the low zone in 5 of 6 years (2025 the exception), a
#   seller wins 11–40% of the time at every horizon to 120d, in every
#   direction, floor regime and CN-US spread regime — so the sell is the
#   pair's STANCE (the bond is not held), never a stand-alone short rule.
HP_DEBT_BOND_SELL_POS = 1.0 / 3.0
# =========================================================================
# THE LOGIC ANCHOR + THE RECENT-HIGH DETERMINATION (2026-11-30, user-
# directed "For hedge pairs, add a logic anchor that set one curve as
# anchor, then another curve as next that should be anchor signal date
# or in any next 5d to trigger, for now just implement for debt" +
# "if debt yield is recently high should buy, otherwise sell" +
# "Not necessarily rsi, study more for how to measure short term
# movements and find recent low/high" + "performance evaluation that
# should do forecast once both signals are trigger").
#
# THE ANCHOR WINDOW: one curve is the ANCHOR (the debt mode's YIELD leg
# — the yield governs the pair per the level refactor), its signal date
# D opens a window [D, D+this many trading rows]; the NEXT curve (the
# index) must trigger on D or within the window for the pair event to
# fire. The EVENT — and therefore the measured forecast (the forward
# blend behind history_signal_performance) — stamps on the NEXT curve's
# trigger day T, the first day BOTH signals have triggered: causal, no
# look-ahead. The study (temp_scripts/
# hp_debt_recent_state_study_2026-11-30.py) measured the difference on
# the window-added events (w10/t5, rally 1.5): from T (both triggered —
# shipped) +0.802% / hit 64% / t +4.94; from D (the anchor day — needs
# the future confirmation, and front-runs the forecast by the D→T
# drift) −1.270% / hit 23%. Same-day remains included (T = D is the
# diff-0 case), so the window RELAXES the shipped same-day AND.
HP_DEBT_ANCHOR_WINDOW = 5
# THE DETERMINATION of "the yield is recently high/low" — competing
# families measured (trailing-range position, z-vs-mean, Wilder RSI on
# the yield, ROC / MA crosses / MACD, short point-in-time bands; RSI one
# candidate, not an assumption). The winner on the state evidence AND
# the only practical anchor class on the pairs: WILDER RSI ON THE YIELD
# LEVEL, ranked in its own SHIFTED trailing-row history (the family's
# bar convention), at DEBT-SPECIFIC windows — 30 primary / 25 secondary,
# deliberately NOT the equity grid (10/14; the equity-default 14 measured
# weaker and 12–13/14 legs only). The state: the RSI in the top / bottom
# tail of its own history = "recently high / low" (high RSI on a yield =
# the yield stretched high = the bond at its all-year LOW price — BUY
# the bond; the sign trap: on a PRICE image the polarity flips). The
# candidate rungs below are the ENTRY grid (window x tail) of the wash's
# recent-high anchor class; the STANCE reads the primary window x tail's
# STATE within the anchor window at the event.
#   state evidence (top-2%, 14 legs): rsi30 +0.104% t +6.18 14/14 ·
#   rsi25 +0.102% t +6.23 14/14 · ep/yr 2.1 · the pair populations
#   (index capitulation within ≤5 rows of the state's entry, under the
#   veto + see-saw): n=66, index +1.18% / hit 71%, bond +0.246% / hit
#   100% (the both-cheap corner); the top-5% rungs the looser fallback.
HP_DEBT_RSI_WINDOWS: tuple[int, ...] = (30, 25)
HP_DEBT_RSI_TAILS: tuple[int, ...] = (2, 5)
HP_DEBT_RSI_RANK_WINDOW = 252     # rows — the RSI's own trailing-rank bar
HP_DEBT_RSI_RANK_MIN = 120        # rows — the rank bar's warm-up
# =========================================================================
# THE YIELD LEGS (2026-11-29, user-directed "besides treasury, there are
# other types of debt, study them"; the study temp_scripts/
# hp_debt_curves_study_2026-11-29.py — all 40 ChinaBond curve x tenor
# candidates as the wash's yield leg over the 4 flagships): the debt
# universe = flagships x these (curve, tenor) pairs, the pair code
# '<index>~<curve>_<tenor>'. The treasury curve's four standard tenors
# + ONE flagship grade per ChinaBond CREDIT family (中短期票据 AAA /
# 城投债 AAA / 二级资本债 AA+ at 1y / 3y / 5y; 同业存单 AAA at 1y — its
# 6m / 9m are near-identical). The GRADES inside a family measured
# indistinguishable (every column within ±0.03 of its siblings; the
# wash populations the same ~75 days), so one grade per family ships;
# the TENOR / TYPE is what differs — the 1Y / NCD legs are LIQUIDITY
# gauges (same-day corr(index return, Δy) ≈ 0.0…0.10, image vol 0.4%),
# the 5Y+ legs the duration see-saw (+0.15…+0.22, the credit curves
# tracking the 5Y treasury): a 1Y / NCD rally extreme during an equity
# wash marked the liquidity-scare washes (the vetoed days -1.6…-2.1%),
# a 10Y / 30Y one the policy-turn rebounds (+3.8% / +4.2%, n=9).
HP_DEBT_YIELD_LEGS: tuple[tuple[str, str], ...] = (
    ("cgb", "1y"), ("cgb", "5y"), ("cgb", "10y"), ("cgb", "30y"),
    ("mtn_aaa", "1y"), ("mtn_aaa", "3y"), ("mtn_aaa", "5y"),
    ("lgbv_aaa", "1y"), ("lgbv_aaa", "3y"), ("lgbv_aaa", "5y"),
    ("t2_aa_plus", "1y"), ("t2_aa_plus", "3y"), ("t2_aa_plus", "5y"),
    ("ncd_aaa", "1y"),
)
# the DEBT-mode subs' universe text on the portfolio fragment
HP_DEBT_UNIVERSE = ("broad-market flagship indices (benchmark_broadmarket "
                    "with a PE source) x the ChinaBond yield legs ("
                    + ", ".join(f"{c} {t}" for c, t in HP_DEBT_YIELD_LEGS)
                    + ")")
# the pair construction: inverse-vol weights over the 60d window,
# lagged one row (the rho estimate is noisy; inverse-vol is the robust
# weighting) — portfolio value = 100*exp(cumsum(log1p(w_a*r_a + w_b*r_b)))
HP_VOL_WINDOW = 60
# the PORTFOLIO TIER's gate + MEMBER BENEFIT BOOST: the portfolio's own
# verdict axis is the BENEFIT it took — the hedge type's claim is max
# drawdown reduction vs the MEAN leg (the worst-leg comparison is
# nearly automatic for any two-asset blend; the mean is the honest
# bar). A group passes when the audited benefit clears the bar AND at
# least one orchestrating cell's own is_valid holds; the passing
# group's member confidence INCREASES by 1 + PF_CONF_FACTOR x
# min(benefit_pp / PF_CONF_UNIT_PP, PF_CONF_CAP) (never a decrease —
# a failed gate stamps scale 1.0), recorded on the
# history_portfolio_signal_performance gate digest.
PF_GATE_METRIC = "max_dd_reduction_vs_mean"
PF_GATE_MIN_PP = 0.0      # the bar: reduction vs the MEAN leg, pp
PF_CONF_UNIT_PP = 5.0     # the benefit depth normalizer: 5pp = 1 unit
PF_CONF_FACTOR = 0.25     # the benefit-boost confidence factor per unit
PF_CONF_CAP = 2.0         # the benefit-boost depth cap (max x1.5)

# ---------------------------------------------------------------------------
# population universes
# ---------------------------------------------------------------------------
# The signals tier's daily scope is the sec_type's FULL universe since
# 2026-11-07 (user-directed "only a small num of codes are run daily,
# now add for all indexes"): --codes 'all' resolves the sec_type's codes
# from its base stats table at run time
# (fetch/inputs._shared.resolve_sec_type_universe). A narrowed run is the
# --codes argument (_common.code_scope.CodeScope: 'test' = the named test
# scope, the 10 study indices — test runs only; or explicit codes). No
# code list lives in this config.
# the options families' universe is DATA-DRIVEN — the sec_type's option
# underlyings from stats.options_terms, resolved per family at run time
# (fetch/inputs._shared.resolve_options_universe; options_wall drops the
# SSE ETF underlyings, whose chain OI is an accumulated-volume
# estimator). The study indices carry no options data.

# ---------------------------------------------------------------------------
# volatility — the realized-vol tail family (2026-11-18)
# ---------------------------------------------------------------------------
# The analysis.volatility panel (the daily realized-vol build) as rule
# cells: the LEVERAGE-EFFECT family — realized-vol peaks cluster at
# price TROUGHS (Black 1976; French-Schwert-Stambaugh 1987 — negative
# returns raise future vol more than positive ones; "local top
# volatility signals local low price", the user's phrasing), and vol
# spikes are EPISODES, not levels (GARCH clustering + mean reversion
# — a top-tail breach is an event). The repo's own capitulation
# populations (rf floor_deep, rebound_capit, ovix panic) measured the
# same washout class; the equity asymmetry keeps the sell side EXIT
# TIMING (tops continue).
#   spike  BUY   the vol axis pierces ABOVE its own trailing top-q
#                adaptive tail while price sits BELOW its 5-rows-ago
#                close — the fear leg (the ovix panic/euphoria
#                direction split: keeps upside euphoria like
#                2024-09-30 out of the buy);
#   crush  SELL  the vol axis below its own bottom-q adaptive tail
#                while price sits within 2% of its trailing-60-row
#                high — complacency AT THE TOP, exit timing (a naked
#                low-vol sell would fire through every calm uptrend;
#                the low-vol anomaly is cross-sectional, not a
#                time-series sell).
# Axes: hv20 = the canonical 20-row close-to-close realized vol,
# ewma = the RiskMetrics fast vol (λ=0.94). Bars are per-code
# adaptive trailing quantiles — the mov_rsi convention (shifted one
# row); nested widest-first carving (the deepest claim counts once).
# Data-driven universe: the codes with volatility rows
# at the sec_type (index only — every index code since 2026-11-29;
# etf/stock skip until the panel widens to them).
VOL_AXES = (
    # (sub-type prefix, frame column)
    ("hv20", "hv_20"),
    ("ewma", "ewma_vol"),
)
# the tail grid — LOCAL (trailing-year) tails, widened 2026-11-18 from
# the first build's all-history {1,2,3}% (user-directed "a rough check
# on 000001 volatility should have 2 dozens local volatility spikes"):
# the 2520d all-history top-1/2/3% tails are DEGENERATE on the panel's
# ~7y history — the whole-history tail sits so high only the 2024-10
# mega-cluster ever breaches it (000001: 1-2 episodes, 4 events total).
# The LOCAL trailing-252d tails match the visible spikes (000001
# episodes with the fear leg: 5%→6, 10%→9, 15%→15, 20%→19; both axes
# union ≈ the two dozen) AND keep the edge — pooled over the 10 study
# indices every tail clears the buy bar hugely (study
# temp_scripts/vol_spike_count_study.py: +1.15..+1.88% blend,
# t=3.3..4.9, hit 57-67%).
VOL_TAIL_PCTS = (5, 10, 15, 20)
# the adaptive bar + depth-sigma windows — LOCAL (the panel's own
# pct_rank_252 convention: trailing 252 rows, >= 60 obs), shifted one
# row (no look-ahead).
VOL_BAR_WINDOW_DAYS = 252
VOL_BAR_MIN_PERIODS = 60
# the spike BUY's fear-leg window: price below its N-rows-ago close
VOL_SPIKE_LEG_WINDOW = 5
# the crush SELL's price-stretch context: within this fraction of the
# trailing VOL_CRUSH_HIGH_WINDOW-row high (both shifted 1 — no
# look-ahead)
VOL_CRUSH_HIGH_WINDOW = 60
VOL_CRUSH_HIGH_FRAC = 0.98

# ---------------------------------------------------------------------------
# signal amplification — the amplifier tier (2026-11-18; the 2026-11-20
# two-level amplifier axis + the margin type; the 2026-11-22 news type)
# ---------------------------------------------------------------------------
# The close-only signal families' intraday strengthener
# (analysis_signals.signal_amplification_rules + _history, written by
# python -m analysis.analysis_signals.signal_amplification): every
# trigger in the nine standalone families reads the CLOSE (RSI, σ-depth,
# MA gap, momentum, histogram); the intraday open/high/low and the
# volume (trading_amount) ride along unused. This tier records the
# recurring day-level anatomy (the amplifier) and BINDS it to the signal
# families it strengthens/discounts. The amplifier axis is TWO-LEVEL:
# the PARENT TYPE (ohlcv — K-line day anatomy / margin — 融资融券
# margin-balance level / news — the daily news-text MARKET state / erp —
# the broad-market equity-bond premium state) + the per-type SUB TYPE
# vocabulary (SIGNAL_AMPLIFIER_CODE when ohlcv,
# SIGNAL_AMPLIFIER_MARGIN_CODE when margin, SIGNAL_AMPLIFIER_NEWS_CODE
# when news, SIGNAL_AMPLIFIER_ERP_CODE when erp).
#
# Two tables:
#   signal_amplification_rules   one row per (code, sec_type, signal_type)
#                                — the binding config (amplifiers[], bars,
#                                base_bp, measured evidence).
#   signal_amplification_history the ORIGINAL RECORD KEEPER — one row per
#                                amplifier day (code, sec_type,
#                                amplifier_type, sub_type, date) with the
#                                day's anatomy facts + the per-binding
#                                amplification applied.
# Data sources: analysis.ohlcv_ext (this tier's own extended tech-stats
# build from stats.*_basic_stats — gaps/wicks/close_pos/prev-day refs/
# amt ratios) + the margin series (stats.{etf,stock}_liquidity_margin
# .rz_balance; indices read analysis.margin_index_series' weighted
# aggregate — NULL for codes without margin data, so no margin amplifier
# days fire there) + history_signals (which bound families fired).
#
# Amplifier strength = base_bp depth-scaled, the CellGate convention:
#   amplify_bp = round(base_bp * (1 + AMP_DEPTH_FACTOR * min(depth, AMP_DEPTH_CAP)))
# capped at |AMP_CAP_BP|; dry_rebound's base is NEGATIVE (a discount).
AMP_DEPTH_FACTOR = 0.5
AMP_DEPTH_CAP = 2
AMP_CAP_BP = 600
# the per-binding measured-evidence floor (rules.evidence.is_valid):
# an amplifier binding is valid when at least this many amplifier days
# had a measurable bound-family response AND the amplifier-day forward
# mean improves on the family's own base with the claimed sign
AMP_EVIDENCE_MIN_N = 3

# the anatomy bars (ohlcv_ext conventions):
AMP_WICK_WINDOW = 252          # trailing window of the wick top-decile bar
AMP_WICK_MIN_PERIODS = 120     # min trailing obs (the ohlc_gaps convention)
AMP_WICK_Q = 0.90              # the top-decile quantile
AMP_AMT_HEAVY_RATIO = 1.5      # 放量: amt_ratio_20 >= this (the AMT_CLIMAX_HEAVY grade)
AMP_AMT_DRY_RATIO = 0.8        # 缩量: amt_ratio_20 <= this (the dry_rebound bar)
AMP_GAP_OPEN_BAR = 0.005       # the up/down-open bar (±0.5% overnight gap)
AMP_BREAKOUT_CLOSE_POS = 0.7   # breakout_confirm's strong-close bar
AMP_BLOWOFF_CLOSE_POS = 0.3    # spike_blowoff's weak-close bar
# the depth-sigma window (gap/breakout depth in the code's own trailing
# return sigma, shifted one row — no look-ahead)
AMP_RET_SIGMA_WINDOW = 252
AMP_RET_SIGMA_MIN_PERIODS = 60

# the MARGIN amplifier bars (the 'margin' parent type, 2026-11-20): the
# 融资余额 (rz_balance; indices read analysis.margin_index_series'
# weighted aggregate) LEVEL vs its own trailing quantile bars — LOW
# balance = leverage washed out (low risk, lower price → BUY
# amplification), HIGH balance = leverage crowding (fragility → SELL
# amplification). Trailing window with the day's own row INCLUDED (the
# anatomy module's wick-bar convention — post-close records, same-day
# observable).
AMP_MARGIN_WINDOW = 252          # trailing window of the margin quantile bars
AMP_MARGIN_MIN_PERIODS = 120     # min trailing obs before a bar exists
AMP_MARGIN_LOW_Q = 0.10          # margin_washout fires at/below this quantile
AMP_MARGIN_HIGH_Q = 0.90         # margin_crowding fires at/above this quantile

# The NEWS amplifier bars (the 'news' parent type, 2026-11-22 —
# migrated from the deleted news_wash detection family the same day:
# the news states AMPLIFY the existing families' signals, never create
# their own). The daily news-text MARKET state panel
# (text.news_text_daily, scope market_all) merged per DATE onto the
# anatomy frame + the per-code weekly aggregates + the drop leg
# (news_anatomy.NewsAnatomy). The performance verification that
# graduated the bars (temp_scripts/
# news_state_signal_vs_amplifier_study.py + the improvement/weekly
# studies, the 10 study indices on the repo's forward-blend contract):
# the deep NEGATIVE tails carry real excess over the +0.276% drift —
# flow_neg >= 5 +1.87% (excess +1.60pp, t=6.70), lex_tone_z <= -1.5
# +1.59% (+1.31pp, t=4.65), sent_z <= -2.0 +0.77% (+0.50pp, t=3.80),
# flow_af <= -1.0 the honest marginal candidate (+0.26pp) — while the
# SELL/euphoria states measured tops-continue (the equity asymmetry),
# hence BUY-side amplifiers except the weekly tone-recovery exit. The
# nested family bar grids COLLAPSED to their primary (deepest measured)
# bars: the amplifier tier has no carve (each amplifier is an
# independent day row) and the shallow remainders measured drift-only;
# depth-scaled amplify_bp scales intensity past the bar.
AMP_NEWS_Z_BAR = -2.0            # sent_shock: sent_z at-or-below
AMP_NEWS_TONE_BAR = -1.5         # tone_panic: lex_tone_z at-or-below
AMP_NEWS_FLOWNEG_BAR = 5         # neg_wave: flow_neg at-least
AMP_NEWS_AF_CALM_BAR = -1.0      # quiet_cov: flow_af at-or-below
# the POSITIVE-extreme divergence bars (the "good news can't lift it"
# pair — euphoric state while the code's own curve falls; the study's
# ungated euphoria states measured tops-continue, the drop-gated
# divergence is the different claim the evidence block judges)
AMP_NEWS_POS_Z_BAR = 1.5         # sent_euphoria: sent_z at-or-above
AMP_NEWS_POS_TONE_BAR = 1.5      # tone_euphoria: lex_tone_z at-or-above
# the INTERACTION bars (the Heston-Sinha flow-beats-tone /
# interaction-is-the-edge finding, the options_vix corr x spike
# precedent): the sentiment shock CONFIRMED by the negative-article
# wave, confirmed again by cross-origin disagreement (disp_z), and the
# tone panic with high disagreement. Measured on the 10 study indices,
# drop-leg gated: z&flow +1.34% / excess +1.07pp / t=5.35; &disp
# +1.74% / +1.46pp / t=6.87 / hit 64%; tone&disp +1.90% / +1.63pp /
# t=7.09 / hit 73% — the measured strongest populations.
AMP_NEWS_ZFLOW_Z_BAR = -1.5      # shock_wave: the shock leg, sent_z at-or-below
AMP_NEWS_ZFLOW_NEG_BAR = 3       # shock_wave: the wave leg, flow_neg at-least
AMP_NEWS_INTER_DISP_BAR = 1.0    # wave/tone_disagree: disp_z at-least
AMP_NEWS_TONE_INTER_BAR = -1.5   # tone_disagree: the tone-panic leg
# the WEEKLY-AGGREGATION bars (the Heston-Sinha horizon finding: daily
# tone dies in <=2 days but weekly aggregation persists ~a quarter —
# the rolling-5 trading-row aggregates, measured WITHOUT the drop leg:
# the weekly aggregate already carries the persistence the leg
# confirms daily): wfn >= 10 +0.77%/t=3.21 both regimes (fwd60 +4.18%);
# wz <= -1 stress +1.85%/t=2.57 vs calm below-bar; wt <= -1 stress
# +5.90%/t=4.51 hit 78% (fwd60 +10.13% — the quarter drift's strongest
# carrier). The SELL companion: the weekly tone RECOVERY exit (wt
# crosses up through 0 after a deep wt episode) — the ONE sell side
# that cleared the bar (the euphoria/coverage sells measured
# below-bar, tops continue).
AMP_NEWS_WEEKLY_WINDOW = 5        # the trading-week rolling window
AMP_NEWS_WEEKLY_Z_BAR = -1.0      # week_shock: mean(sent_z,5) at-or-below
AMP_NEWS_WEEKLY_FLOWNEG_BAR = 10  # week_neg_wave: sum(flow_neg,5) at-least
AMP_NEWS_WEEKLY_TONE_BAR = -1.0   # week_tone: mean(lex_tone_z,5) at-or-below
AMP_NEWS_WEEKLY_TONE_REC_LOOKBACK = 10  # the recovery's deep-episode memory
# the UNDERLYING DIRECTION FILTER leg of every DAILY news amplifier:
# the code's own price below its N-rows-ago close (the volatility
# VOL_SPIKE_LEG_WINDOW convention — trigger-time observable). The
# improvement study's window grid {none, 3, 5, 10} measured FLAT (the
# leg is a per-code confirmation, not a pooled filter) — 5 stands.
AMP_NEWS_DROP_LEG_WINDOW = 5

# The ERP amplifier bars (the 'erp' parent type, 2026-11-29 —
# user-directed "study if it could get used as signal amplification",
# the equity side "only study about broad market index such as 沪深300"):
# the EQUITY-BOND PREMIUM (股债性价比 = 100/PE − the 10Y CGB yield) of
# the broad-market SOURCE index as a MARKET-level valuation state,
# merged per DATE onto every code (erp_anatomy.ErpAnatomy over
# analysis.debt_equity_premium). The study that fixed the bars
# (temp_scripts/erp_signal_vs_amplifier_study_2026-11-29.py — the
# AmplificationEvidence convention on the 10 study indices, the 20-day
# forward blend): as a stand-alone TRIGGER the premium has no edge at
# this horizon (temp_scripts/hp_debt_erp_study_2026-11-29.py), as an
# AMPLIFIER of the fired families it does — the CHEAP regime
# (z756 >= +1.0: rf_break +1.47pp t=4.75, mov_rsi +0.71pp t=3.30,
# momentum +0.70pp t=3.07, crowdedness +0.98pp t=2.75; deepening
# monotonically with the z — >= +1.5 lifts +1.1..+2.8pp, concentrated
# in the 2022-24 cheap regime), the premium ABOVE its own trailing
# 60-row mean (cheapening in progress — CITIC's trend-confirmed pivot:
# bollinger +0.78pp t=3.45, rf_break +0.59pp t=3.12, mov_rsi +0.14pp
# t=2.38, 6 of 6 years positive — the most time-robust state), the RICH
# regime (z756 <= -1.0) the momentum family's SELL only (+0.60pp
# t=4.75) — it does NOT discount buys (the dip-buying signals still
# work when equities are expensive; the hypothesised BUY-discount
# measured flat). BUY-side amplifiers except the one momentum exit.
AMP_ERP_SOURCE_CODE = "000300"    # the 沪深300 flagship — the sell-side textbook premium input
AMP_ERP_CHEAP_Z = 1.0             # erp_cheap: erp_z_756 at-or-above
AMP_ERP_RICH_Z = -1.0             # erp_rich: erp_z_756 at-or-below
AMP_ERP_TREND_WINDOW = 60         # erp_rising: the premium's trailing-mean window (rows)

# THE BINDING MATRIX — which amplifier strengthens which family, at
# which action side, at what base strength (bp; NEGATIVE = discount).
# NESTED per the two-level amplifier axis (2026-11-20): the outer key is
# the PARENT TYPE (decodes via SIGNAL_AMPLIFIER_TYPE_CODE — "ohlcv" /
# "margin"), the inner key the specific pattern ('signal_amplifier'
# vocabulary when ohlcv, 'signal_amplifier_margin' vocabulary when
# margin). Family labels decode via SIGNAL_TYPE_CODE. The v1 scope is
# the standalone close-price families whose signals the day anatomy can
# genuinely qualify — the options families (their own universe/derivative
# axis), the portfolio tier (hedge_pairs / hp_rsi) and the market-level
# breadth rules are out of scope. Bases are priors (the CellGate
# convention: a measured base scaled by depth), not fitted — the
# evidence block on the rules row is the honest verdict.
AMP_BINDINGS: dict[str, dict[str, tuple[tuple[str, str, int], ...]]] = {
    "ohlcv": {
        # BUY-side reversion amplifiers — capitulation/washout anatomy
        # strengthens the buy side of the reversion families
        "flush_washout": (
            ("mov_rsi", "buy", 150), ("bollinger", "buy", 120),
            ("rebound", "buy", 180), ("rf_break", "buy", 120),
            ("volatility", "buy", 100), ("crowdedness", "buy", 100),
        ),
        "gap_reclaim": (
            ("mov_rsi", "buy", 120), ("bollinger", "buy", 100),
            ("rebound", "buy", 150), ("macd", "buy", 100),
        ),
        # BUY continuation — a volume-confirmed breakout strengthens the
        # breakout/continuation families' buy
        "breakout_confirm": (
            ("rf_break", "buy", 180), ("ma_cross", "buy", 120),
            ("macd", "buy", 100), ("momentum", "buy", 100),
            ("rebound", "buy", 100),
        ),
        # SELL-side exit amplifiers — blow-off/exhaustion anatomy
        # strengthens the exit-timing sell
        "spike_blowoff": (
            ("mov_rsi", "sell", 120), ("bollinger", "sell", 100),
            ("momentum", "sell", 100), ("volatility", "sell", 100),
            ("crowdedness", "sell", 100),
        ),
        "exhaustion_gap": (
            ("ma_cross", "sell", 100), ("macd", "sell", 100),
            ("momentum", "sell", 100),
        ),
        # the BUY DISCOUNT — 缩量弱反弹 (an up close on shrinking
        # participation) is fade-prone: the bound families' buy is
        # DISCOUNTED (negative base), deeper dryness discounts harder
        "dry_rebound": (
            ("rebound", "buy", -120), ("ma_cross", "buy", -100),
            ("macd", "buy", -100),
        ),
    },
    "margin": {
        # margin_washout (融资余额低位, 2026-11-20): rz_balance at/below
        # its own trailing-252d q10 bar — leverage washed out. LOW
        # margin indicates LOW risk and a LOWER price: the de-risked
        # balance strengthens the reversion families' BUY (the
        # flush_washout binding set — the same reversion thesis on the
        # leverage axis)
        "margin_washout": (
            ("mov_rsi", "buy", 120), ("bollinger", "buy", 100),
            ("rebound", "buy", 150), ("rf_break", "buy", 120),
            ("volatility", "buy", 100), ("crowdedness", "buy", 100),
        ),
        # margin_crowding (融资余额高位, 2026-11-20): rz_balance at/above
        # its own trailing-252d q90 bar — leverage crowding, the
        # fragile side; strengthens the exit-timing families' SELL
        # (the spike_blowoff binding set's mirror)
        "margin_crowding": (
            ("mov_rsi", "sell", 100), ("bollinger", "sell", 100),
            ("momentum", "sell", 100), ("volatility", "sell", 100),
            ("crowdedness", "sell", 120),
        ),
    },
    "news": {
        # the NEWS state amplifiers (2026-11-22, migrated from the
        # deleted news_wash detection family): the daily news-text
        # MARKET state amplifies the EXISTING families' signals —
        # deep-negative states on the code's own drop leg mark the
        # capitulation washout (BUY reversion), the weekly tone
        # recovery marks the exit (SELL). BUY subs bind the reversion
        # set (the flush_washout / margin_washout convention); bases
        # scale with the studies' measured strength — priors, the
        # evidence block is the honest verdict.
        "tone_disagree": (          # tone&disp +1.90% t=7.09 — strongest
            ("mov_rsi", "buy", 170), ("bollinger", "buy", 150),
            ("rebound", "buy", 190), ("rf_break", "buy", 150),
            ("volatility", "buy", 130), ("crowdedness", "buy", 130),
        ),
        "wave_disagree": (          # z&flow&disp +1.74% t=6.87
            ("mov_rsi", "buy", 160), ("bollinger", "buy", 140),
            ("rebound", "buy", 180), ("rf_break", "buy", 140),
            ("volatility", "buy", 120), ("crowdedness", "buy", 120),
        ),
        "neg_wave": (               # flow_neg >= 5: +1.87% / excess +1.60pp
            ("mov_rsi", "buy", 150), ("bollinger", "buy", 130),
            ("rebound", "buy", 170), ("rf_break", "buy", 130),
            ("volatility", "buy", 110), ("crowdedness", "buy", 110),
        ),
        "tone_panic": (             # lex_tone_z <= -1.5: +1.59% t=4.65
            ("mov_rsi", "buy", 140), ("bollinger", "buy", 120),
            ("rebound", "buy", 160), ("rf_break", "buy", 120),
            ("volatility", "buy", 110), ("crowdedness", "buy", 110),
        ),
        "shock_wave": (             # sent_z & flow_neg: +1.34% t=5.35
            ("mov_rsi", "buy", 130), ("bollinger", "buy", 110),
            ("rebound", "buy", 150), ("rf_break", "buy", 110),
            ("volatility", "buy", 100), ("crowdedness", "buy", 100),
        ),
        "sent_shock": (             # sent_z <= -2.0: +0.77% t=3.80
            ("mov_rsi", "buy", 100), ("bollinger", "buy", 90),
            ("rebound", "buy", 120), ("rf_break", "buy", 90),
            ("volatility", "buy", 80), ("crowdedness", "buy", 80),
        ),
        "quiet_cov": (              # flow_af <= -1.0: marginal +0.26pp
            ("mov_rsi", "buy", 60), ("bollinger", "buy", 50),
            ("rebound", "buy", 70), ("rf_break", "buy", 50),
            ("volatility", "buy", 40), ("crowdedness", "buy", 40),
        ),
        # the weekly aggregates (no drop leg — the aggregate carries
        # the persistence): wt <= -1 stress +5.90% hit 78% (fwd60
        # +10.13%), wz <= -1 stress +1.85%, wfn >= 10 +0.77% both
        "week_tone": (
            ("mov_rsi", "buy", 140), ("bollinger", "buy", 120),
            ("rebound", "buy", 160), ("rf_break", "buy", 120),
            ("volatility", "buy", 110), ("crowdedness", "buy", 110),
        ),
        "week_shock": (
            ("mov_rsi", "buy", 110), ("bollinger", "buy", 100),
            ("rebound", "buy", 130), ("rf_break", "buy", 100),
            ("volatility", "buy", 90), ("crowdedness", "buy", 90),
        ),
        "week_neg_wave": (
            ("mov_rsi", "buy", 100), ("bollinger", "buy", 90),
            ("rebound", "buy", 120), ("rf_break", "buy", 90),
            ("volatility", "buy", 80), ("crowdedness", "buy", 80),
        ),
        # the positive-extreme divergence pair ("good news can't lift
        # a falling market" — euphoric state on the drop leg);
        # faithful BUY-side migration, modest priors, the evidence
        # block judges each binding
        "sent_euphoria": (
            ("mov_rsi", "buy", 80), ("bollinger", "buy", 70),
            ("rebound", "buy", 90), ("rf_break", "buy", 70),
            ("volatility", "buy", 60), ("crowdedness", "buy", 60),
        ),
        "tone_euphoria": (
            ("mov_rsi", "buy", 80), ("bollinger", "buy", 70),
            ("rebound", "buy", 90), ("rf_break", "buy", 70),
            ("volatility", "buy", 60), ("crowdedness", "buy", 60),
        ),
        # the ONE sell side (exit timing): the weekly tone recovery —
        # wt crosses up through 0 after a deep episode; binds the
        # exit-timing set (the spike_blowoff convention)
        "week_tone_recovery": (
            ("mov_rsi", "sell", 100), ("bollinger", "sell", 100),
            ("momentum", "sell", 100), ("volatility", "sell", 100),
            ("crowdedness", "sell", 110),
        ),
    },
    "erp": {
        # The ERP state amplifiers (2026-11-29): the broad-market
        # equity-bond premium (the 沪深300 premium, merged per DATE onto
        # every code) AMPLIFIES the EXISTING families' signals — the
        # CHEAP regime and the cheapening trend strengthen the BUY side,
        # the RICH regime the momentum family's SELL. Bases scale with
        # the study's measured deltas — priors, the evidence block is
        # the honest verdict (temp_scripts/
        # erp_signal_vs_amplifier_study_2026-11-29.py).
        "erp_cheap": (              # z756 >= +1.0: rf_break +1.47pp t=4.75
            ("rf_break", "buy", 150), ("crowdedness", "buy", 120),
            ("mov_rsi", "buy", 120), ("momentum", "buy", 110),
        ),
        "erp_rising": (             # above the 60-row mean: bollinger +0.78pp, rf_break +0.59pp — 6/6 yrs
            ("bollinger", "buy", 110), ("rf_break", "buy", 110),
            ("mov_rsi", "buy", 70),
        ),
        "erp_rich": (               # z756 <= -1.0: momentum SELL +0.60pp t=4.75 — the one sell side
            ("momentum", "sell", 100),
        ),
    },
}
