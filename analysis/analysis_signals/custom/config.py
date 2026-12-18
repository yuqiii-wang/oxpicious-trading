"""Config of analysis.analysis_signals.custom — the CUSTOM rules tier.

The lightweight signal family behind the Analysis Signals "Custom" page:
its OWN table pair (analysis_signals.custom_rules + custom_signals,
modelled on the signal tier's signal_rules + history_signals) and its
own module (the valuation/risks tier shape — NOT a SIGNAL_FAMILY_ENTRIES
entry). FIRED AS DEFINED (user-directed 2026-12-10): no measured gate
or pooled verdict SUPPRESSES a fire or a rule row — the rule triggers
on every qualifying day its definition names and the measured evidence
(n / dir_ave_pct / hit_rate over the fixed forward blend) is
INFORMATIONAL only.

CELL MIGRATION (2026-12-11, user-directed "migrate to Sub signal
Action Valid trend regime Bar Evidence Entry aligned to short term
movs", then the same day "in simple, no trend, just all"): the rules
rows are the CELL grammar of the Short-Term Movs rules panel — one row
per (code, sub_type, action) with BOTH context axes stamped the
CONSTANT POOLED 4 'all' (the sparse-population convention — the
retired options families' shape: trend 4 + regime 4; the fixed
definition measures ONE population per side, nothing varies by trend
or regime). is_valid restates the signal tier's side bar
(GATE_DIR_AVE_MIN) as an INFORMATIONAL reading — never a suppressor.
The EVENTS keep their fire-day trend (analysis.trends attach_trend) as
context for the history panel.

THE FIRST RULE — open_close_gap (signal_sub_type 6600), v3
(2026-12-10 user-directed rework "Define gap as close to close, or open
to close, should be over 5d 60% gap > 0.7 std and at least one day gap
>1.25 std, or two days >1 std, action trigger on < 0.7 std", the day
bar lowered to 0.6 the same day, user-directed "Update 0.7 to 0.6"):

  GAUGES      the day's GAP = its move in σ units on EITHER gauge —
              body:  |close - open|      / sigma_body
              close: |close - prev_close| / sigma_close
              (each σ the trailing GAP_STD_WINDOW-row std of that
              gauge's own magnitudes, min GAP_STD_MIN_PERIODS, SHIFTED
              one row — no look-ahead). The day's gap READING is the
              LARGER of the two (max) — one predicate serves every
              clause: "> x" = either gauge beyond, "< x" = both quiet.
  quiet day   gap_day < GAP_BAR                    (the trigger day —
              both gauges below the bar)
  down day    ((open - close) > GAP_BAR * sigma_body)
              OR ((prev_close - close) > GAP_BAR * sigma_close)
              — a DOWN move beyond the bar on either gauge
  up day      ((close - open) > GAP_BAR * sigma_body)
              OR ((close - prev_close) > GAP_BAR * sigma_close)
  displacement day = gap_day > DISPLACEMENT_BAR
              (either gauge beyond 1.25σ, direction-neutral)
  big day     gap_day > DISPLACEMENT_ALT_BAR       (either gauge > 1σ)
  BUY on T    = quiet[T] AND a down-stretch ending at T: a window
              [cutoff, T] of >= STRETCH_MIN_DAYS traded rows whose
              DOWN-day share >= STRETCH_MAJORITY, extended backward
              while it keeps qualifying, stopping at the first failure
              — the cutoff = that most recent qualifying stretch's
              first day (capped at STRETCH_MAX_DAYS) — AND the stretch
              CONTAINS a displacement: >= 1 displacement day OR
              >= DISPLACEMENT_ALT_DAYS big days.
  SELL on T   = the exact mirror on the up-stretch (exit timing — the
              equity asymmetry: tops continue).
  One signal per stretch episode (the first quiet day inside a run of
  qualifying days; re-fires after the condition resets).

The stretch walk-back is a data-dependent backward scan — the ONE
sanctioned host-numpy boundary (row x window 2D grid, capped at
STRETCH_MAX_DAYS) in engine.py; everything else is whole-frame grouped
compute (cudf-dtypes).

THE FOURTH RULE — no_jump (signal_sub_type 6604, 2026-12-13,
user-directed "no action of sell nor buy if close to close has a large
gap"): the tier's NO-ACTION rule — the day whose close-to-close gap
reads beyond NO_JUMP_BAR in σ units (the CLOSE gauge alone) fires BOTH
sides at a fixed NEGATIVE confidence (NO BUY / NO SELL). The bar was
set by a 2-year audit (NO_JUMP_AUDIT below carries the measured
record).

THE NO-ACTION RULES (signal_sub_type 6605..6609, 2026-12-13): the
prior-knowledge study split the jump day — each ONE-SIDED rule blocks
the action its measured days say loses and frees the other
(no_capitulation_sell / no_breakout_sell / no_climax_buy /
no_lone_jump_buy), no_jump keeps the direction-neutral remainder, and
no_panic_sell is the usual rule beyond the jump day (THE NO-ACTION
RULES below carries the table + the measured record).
"""
from __future__ import annotations

# sec_types the tier computes (equity scopes only — the rule reads
# open/close; industry/debt are out of scope).
SEC_TYPES = ("index", "etf", "stock")

TABLE_RULES = "analysis_signals.custom_rules"
TABLE_SIGNALS = "analysis_signals.custom_signals"

RULES_OUT_COLUMNS = [
    "code", "sec_type", "signal_type", "signal_sub_type",
    "trend", "regime_state", "action", "is_valid",
    "rule_entry", "rule_params",
]
SIGNALS_OUT_COLUMNS = [
    "code", "sec_type", "signal_type", "signal_sub_type", "date", "action",
    "trend",
    "signal", "signal_reference", "cutoff_date", "stretch_days",
    "side_share", "confidence",
]

# label codes (static.label_dim mirrors — _common.labels)
SIGNAL_TYPE_CUSTOM = 20      # 'custom'
SUB_TYPE_OPEN_CLOSE_GAP = 6600   # 'open_close_gap'
SUB_TYPE_EMA6_SLOPE_GAP = 6601   # 'ema6_slope_gap' (2026-12-11 — the
                                 # tier's second rule; 'ma5_slope_gap'
                                 # until the 2026-12-12 EMA6 rename)
SUB_TYPE_EMA6_SLOPE_DEACCELERATION = 6603  # 'ema6_slope_deacceleration'
                                 # (2026-12-12 as the SELL-ONLY
                                 # 'ema6_slope_drop'; renamed + the BUY
                                 # mirror the same day — the turn sub
                                 # rule 6602 'ema6_slope_turn' REMOVED
                                 # 2026-12-12, user-directed)
SUB_TYPE_NO_JUMP = 6604      # 'no_jump' (2026-12-13 — the tier's fourth
                             # rule and its first NO-ACTION rule: a jump
                             # day fires BOTH sides at NEGATIVE confidence;
                             # since the prior-knowledge study the same day
                             # it is the DIRECTION-NEUTRAL REMAINDER — the
                             # jump days no one-sided rule resolves)
# the NO-ACTION sub signal rules (2026-12-13, user-directed "study and add
# history 5d or more day ema ... and ohlc and close to close gap as prior
# knowledge to make no action decision ... also study to improve the no
# action rules to increase more actions; also study only what usually no
# action rules should be, then implement as sub signal rules"): each
# ONE-SIDED — it blocks the action its measured days say LOSES and frees
# the other; every jump day belongs to exactly one of them or to no_jump
SUB_TYPE_NO_CAPITULATION_SELL = 6605   # 'no_capitulation_sell' — NO SELL
                             # on the DOWN jump that reverts (all scopes)
SUB_TYPE_NO_BREAKOUT_SELL = 6606       # 'no_breakout_sell' — NO SELL on
                             # the UP jump that continues (all scopes)
SUB_TYPE_NO_CLIMAX_BUY = 6607          # 'no_climax_buy' — NO BUY on the
                             # index UP jump on a volume climax
SUB_TYPE_NO_LONE_JUMP_BUY = 6608       # 'no_lone_jump_buy' — NO BUY on the
                             # ETF jump the market did not join
SUB_TYPE_NO_PANIC_SELL = 6609          # 'no_panic_sell' — NO SELL on the
                             # ETF NON-jump day far below its EMA6
# the CONFLICT no-action rules (2026-12-16, user-directed "investigate
# strategy singleton custom no action, there are only a few no action
# signals, study more to populate more no action; ok to add compounding
# to study signal combination; study existing no action rules to
# understand general purposes of the no action which should be to avoid
# buy/sell with already missed opportunities"): the COMPOUNDING CANCEL
# lens as a mark — on a day a POSITIVE custom rule fired, an OPPOSITE-
# side REGULAR-family signal (analysis_signals.history_signals,
# confidence >= 0) fired the SAME day; each blocks the action the custom
# rule fired, where that action measured a loss
SUB_TYPE_NO_CONFLICT_BUY = 6610        # 'no_conflict_buy' — NO BUY on a
                             # custom BUY fire the day a regular SELL
                             # signal fired (the compounding cancel)
SUB_TYPE_NO_CONFLICT_SELL = 6611       # 'no_conflict_sell' — NO SELL on a
                             # custom SELL fire the day a regular BUY
                             # signal fired
ACTION_BUY = 0               # 'action' 0 buy / 1 sell
ACTION_SELL = 1
RULE_ENTRY = "OpenCloseGapRule"
RULE_ENTRY_EMA6 = "Ema6SlopeGapRule"
RULE_ENTRY_EMA6_DEACCELERATION = "Ema6SlopeDeaccelerationRule"
RULE_ENTRY_NO_JUMP = "NoJumpRule"
RULE_ENTRY_NO_CAPITULATION_SELL = "NoCapitulationSellRule"
RULE_ENTRY_NO_BREAKOUT_SELL = "NoBreakoutSellRule"
RULE_ENTRY_NO_CLIMAX_BUY = "NoClimaxBuyRule"
RULE_ENTRY_NO_LONE_JUMP_BUY = "NoLoneJumpBuyRule"
RULE_ENTRY_NO_PANIC_SELL = "NoPanicSellRule"
RULE_ENTRY_NO_CONFLICT_BUY = "NoConflictBuyRule"
RULE_ENTRY_NO_CONFLICT_SELL = "NoConflictSellRule"

# THE VOCABULARY GROUPS (2026-12-17, the strategy singleton's gate-kernel
# consumption — the SINGLE SOURCE the strategy tier imports; before this
# the gate dims hardcoded their own copy of the positive tuple in
# strategy.factors_and_algos._kernel.gate_dims): the POSITIVE rules fire
# replayable actions and ride the gate as per-side dims
# (``custom:<sub>:<side>``); the NO-ACTION rules are advice against an
# action (confidence < 0) and reach the singleton only through their
# ADMITTED marks — of those, 6604 no_jump is structurally outside the
# admission view (its gate is the premise reading, no measured-harm
# side; the marks view filters ``BETWEEN 6605 AND 6611``), so the
# trainable admission flags cover exactly ADMITTED_RULE_SUB_TYPES.
POSITIVE_RULE_SUB_TYPES: tuple = (
    SUB_TYPE_OPEN_CLOSE_GAP,
    SUB_TYPE_EMA6_SLOPE_GAP,
    SUB_TYPE_EMA6_SLOPE_DEACCELERATION,
)
NO_ACTION_RULE_SUB_TYPES: tuple = (
    SUB_TYPE_NO_JUMP,
    SUB_TYPE_NO_CAPITULATION_SELL,
    SUB_TYPE_NO_BREAKOUT_SELL,
    SUB_TYPE_NO_CLIMAX_BUY,
    SUB_TYPE_NO_LONE_JUMP_BUY,
    SUB_TYPE_NO_PANIC_SELL,
    SUB_TYPE_NO_CONFLICT_BUY,
    SUB_TYPE_NO_CONFLICT_SELL,
)
ADMITTED_RULE_SUB_TYPES: tuple = NO_ACTION_RULE_SUB_TYPES[1:]
TREND_POOLED = 4             # 'trend' 4 'all' — the tier's CONSTANT
                             # trend stamp (user-directed 2026-12-11 "in
                             # simple, no trend, just all"; the sparse-
                             # population convention, trend 4 + regime 4)
REGIME_POOLED = 4            # 'regime' 4 'all' — the tier's CONSTANT
                             # regime stamp (REGIME_FREE convention)

# --- the open_close_gap rule constants (v3, 2026-12-10; bar 0.7 -> 0.6
# the same day, user-directed "Update 0.7 to 0.6") --------------------------
GAP_BAR = 0.6                # sigma units: THE day bar — a stretch day is a
                             # directional-gap day beyond it (down for buy /
                             # up for sell, either gauge), the trigger day's
                             # gap (the LARGER gauge) sits below it
GAP_STD_WINDOW = 510         # trailing rows of BOTH gauges' own std
                             # (the body gap and the close-to-close gap —
                             # the same construction per gauge). THE
                             # TRAILING 2Y (510 rows = 2 x the 255-row
                             # year) since 2026-12-13, user-directed
                             # "set up the lookback period to 2 year not
                             # current 252d to study std": the gap bar
                             # reads a two-year σ norm, so one year's
                             # regime shift alone does not set it
GAP_STD_MIN_PERIODS = 60     # warm-up head: NaN sigma -> no triggers
DISPLACEMENT_BAR = 1.25      # the stretch must contain >= 1 day with its
                             # gap beyond this bar (either gauge,
                             # direction-neutral)
DISPLACEMENT_ALT_BAR = 1.0   # ... OR >= DISPLACEMENT_ALT_DAYS days beyond
DISPLACEMENT_ALT_DAYS = 2    # this softer bar (the two-alternative
                             # displacement test)
STRETCH_MIN_DAYS = 5         # "over 5d" — the window minimum
STRETCH_MAJORITY = 0.60      # the 60% directional-gap-day share bar
STRETCH_MAX_DAYS = 60        # the backward-extension cap (the walk-back
                             # grid's width budget; a longer qualifying
                             # run reads as a 60-day stretch)

# --- the ema6_slope_gap + ema6_slope_deacceleration rule constants
# (2026-12-11 as ma5_*; renamed + rebased to EMA6 2026-12-12, user-
# directed "update to EMA6, and correct naming as well to EMA6, and
# there is existing EMA6 in analysis so do not duplicate calculation";
# the gap rule originally user-directed "add in analysis signals simple
# rules for gap, that if prev stretch 5d or more see consistent ma5
# slope >0 on narrow gap < 0.4 std trigger sell, on slope <0 trigger
# buy"; the deacceleration rule 2026-12-12 as the SELL-ONLY
# ema6_slope_drop "write a sell-only rule EMA6 Slope Drop ...", the
# slope precondition UPDATED the same day "update in EMA6 Slope Drop,
# slope at least two days be higher than average to trigger sells",
# then RENAMED + given the BUY MIRROR the same day, user-directed
# "rename EMA6 Slope Drop to EMA6 Slope Deacceleration, then mirror
# Sell for EMA6 Slope Deacceleration to implement for Buy as well" —
# the turn sub rule ema6_slope_turn 6602 REMOVED the same day) --------
# The shared EMA6 machinery: EMA6 is READ, never recomputed — the
# builds' precomputed stats.{sec_type}_tech_stats.ema6 (span=6,
# adjust=False, the recursive EMA whose recent days carry exponentially
# heavier weight; α = 2/7 on the newest day), LEFT JOINed by the fetch
# (the macd family's value-source precedent — ONE EMA construction in
# the repo). slope = EMA6 vs its prior-row value.
# The two rules differ in the stretch + TRIGGER day: ema6_slope_gap
# reads the >= EMA6_SLOPE_STRETCH_DAYS consistent-sign slope stretch
# and fires a NARROW-gap day (< EMA6_GAP_BAR, both gauges quiet)
# INSIDE it (slope > 0 → SELL, slope < 0 → BUY; one fire per stretch
# episode — the open_close_gap convention); ema6_slope_deacceleration
# reads the >= EMA6_DEACC_AVG_STRETCH_DAYS above/below-AVERAGE slope
# stretch and fires the BIG-gap day (> EMA6_DEACC_GAP_BAR) whose
# curvature has turned AGAINST the stretch (above-average climb +
# negative curvature → SELL, below-average decline + positive
# curvature → BUY; every qualifying day fires — no episode dedup).
EMA6_SPAN = 6                # the slope's EMA span — READ from
                             # stats.*_tech_stats.ema6 (4-decimal build
                             # resolution), never recomputed here
EMA6_GAP_BAR = 0.4           # sigma units: the ema6_slope_gap
                             # NARROW-gap trigger bar — the trigger
                             # day's gap reading (the larger gauge)
                             # sits below it
EMA6_SLOPE_STRETCH_DAYS = 5  # "5d or more" consistent-slope run — the
                             # minimum length of the PREV stretch, the
                             # ema6_slope_gap rule; the σ machinery is
                             # the shared GAP_STD_WINDOW /
                             # GAP_STD_MIN_PERIODS construction above
EMA6_DEACC_GAP_BAR = 1.0     # sigma units: the ema6_slope_
                             # deacceleration BIG-gap trigger bar
                             # (2026-12-12, user-directed "on day gap
                             # > 1.0 std") — the trigger day's gap
                             # reading (the larger gauge, the SAME
                             # shared construction) sits ABOVE it; the
                             # rule fires BEYOND the bar (the two gap
                             # rules' fires sit under theirs). The
                             # big-gap day after the above/below-
                             # average-EMA6-slope PREV stretch (below)
                             # is the blow-off / the sharp reversal
                             # (sell exit timing / buy reversal; every
                             # qualifying day fires — fired as
                             # defined). The 2026-12-12 study
                             # (temp_scripts/ema6_slope_drop_study_
                             # 2026-12-12.py, 10 test indices) judged
                             # the FIRST build's population (the
                             # >= 5-day rising-stretch precondition);
                             # the same day the slope precondition was
                             # UPDATED (user-directed "update in EMA6
                             # Slope Drop, slope at least two days be
                             # higher than average to trigger sells").
EMA6_DEACC_AVG_WINDOW = 255  # trailing rows of the EMA6 slope's OWN
                             # mean — the above/below-average bar
                             # (2026-12-12 user-directed "slope at
                             # least two days be higher than
                             # average"): the slope is judged against
                             # its own trailing-year norm — KEPT at the
                             # year when the rule's σ gauges widened to
                             # the trailing 2y (GAP_STD_WINDOW,
                             # 2026-12-13 user-directed std-lookback
                             # restudy): the average is the stretch's
                             # momentum norm, not a σ gauge. SHIFTED
                             # one row — the day's own slope never
                             # enters its own average (the σ-gauge
                             # convention)
EMA6_DEACC_AVG_MIN_PERIODS = 60  # the mean's warm-up head (the shared
                             # GAP_STD_MIN_PERIODS convention: a NaN
                             # average is no bar and breaks the run)
EMA6_DEACC_AVG_STRETCH_DAYS = 2  # "at least two days" — the minimum
                             # length of the consecutive ABOVE-AVERAGE
                             # (sell side) / BELOW-AVERAGE (buy side)
                             # run ending the day BEFORE the trigger
                             # (the prev-stretch convention; the
                             # trigger day's own slope is free)
EMA6_DEACC_MIN_CURV_PCT = 0.002  # the deacceleration rule's CURVATURE
                             # guard (2026-12-12, user-directed "do
                             # not sell if curve is accelerating, or
                             # almost unchange, i.e., curvature
                             # changes signs"; the BUY mirror the same
                             # day): the trigger day must be a REAL
                             # deacceleration of its stretch's side —
                             # its curvature (the slope's own one-row
                             # change) turned NEGATIVE (the
                             # above-average climb rolls over → SELL)
                             # or POSITIVE (the below-average decline
                             # deaccelerates → BUY) by at least this
                             # many % of close; an ACCELERATING day
                             # (curvature still with the stretch) or
                             # an ALMOST-UNCHANGED day (|curvature|
                             # below the floor) never fires. Numerics
                             # guard only, not an economic bar — the
                             # floor sits at/above the storage
                             # resolution for closes >= 10 (two
                             # 4-decimal slopes differ by 0.0002;
                             # /close*100 = 0.02/close), so the sign
                             # comparison is never decided by
                             # quantization noise (the retired turn
                             # rule's EMA6_TURN_MIN_SLOPE_PCT
                             # convention).

# --- the no_jump rule constants (2026-12-13, user-directed "in analysis
# custom signal, add a new family no jump, that is no action of sell nor
# buy if close to close has a large gap; study stats by 2 year audit what
# std should be to set up as threshold, proof by recent future extremes
# are coming near") -----------------------------------------------
# THE RULE (sub_type 6604): a JUMP day is one whose CLOSE-TO-CLOSE gap
# |close - prev close| reads BEYOND NO_JUMP_BAR in σ units — the CLOSE
# gauge ALONE (the rule names close to close; the other rules read the
# LARGER of the two gauges), σ = the shared GAP_STD_WINDOW-row trailing
# std of that gauge's own magnitudes (min GAP_STD_MIN_PERIODS, SHIFTED
# one row — the day never sets its own bar). Every jump day fires TWO
# rows: its buy side and its sell side, BOTH at the fixed NEGATIVE
# confidence NO_JUMP_CONF_BP — NO BUY and NO SELL, the signal tier's
# no-action contract (advice AGAINST the action at this price, never the
# inverse action; the same day's no-action sub signal rules' shape: an
# independent sub type, the declined side on the action column). The
# rule is DIRECTION-NEUTRAL by definition (an up jump and a down jump
# alike) and every qualifying day fires (fired as defined).
# "THE 2 YEAR" rides BOTH readings: the σ is the tier's trailing 2Y std
# (GAP_STD_WINDOW, the same day's std-lookback restudy) AND the audit
# that set the bar is the most recent 2 years of data.
NO_JUMP_BAR = 4.5             # σ units: the JUMP bar — the day's
                              # close-to-close gap reading must sit
                              # BEYOND it (excess positive on every fire)
NO_JUMP_NEAR_DAYS = 5         # the PROOF horizon (traded rows): "the
                              # next extreme comes near" = another jump
                              # day within this many of the code's own
                              # traded rows; the informational validity
                              # reading's leg
NO_JUMP_NEAR_HORIZONS = (1, 2, 3, 5, 10)   # the horizons the rule row's
                              # evidence reports (the audit's ladder)
NO_JUMP_LIFT_MIN = 2.0        # the informational validity bar: on this
                              # security's own jump days the near-extreme
                              # rate must reach this multiple of the
                              # same security's base rate (non-jump days)
NO_JUMP_MIN_FIRES = 10        # ... over at least this many measured jump
                              # days (a thinner history reads not passed)
NO_JUMP_CONF_BP = -150        # the fixed NEGATIVE confidence of every
                              # no_jump row — the no-action tier's
                              # deliberate magnitude (the signal tier's
                              # NO_ACTION_CONF_BP convention: the marker
                              # is the product, the magnitude a severity
                              # hint), NOT a measured edge (the custom
                              # tier's -200bp reject-bar clamp governs
                              # MEASURED tiers only)
# THE EX-RIGHTS GUARD (2026-12-13, found at the first population): the
# stock series the tier reads (stats.stock_basic_stats.close) is
# UNADJUSTED — stats.stock_adjustment is an empty table and the
# exchange's own adjusted prev_close rides only ~1/3 of the rows — so a
# bonus-share / split ex-date shows as a close-to-close move NO traded
# day can produce: a fake jump (002594's 2025-07-29 10-for-30 ex-date
# read 50.7σ on a +0.37% day) that also lifts the stock's own bar
# several-fold for the next two years (one -67% gap inside the trailing
# window). On the first population 172 of the 10,481 stock jump days
# were such moves, and the σ they poisoned had been suppressing 371
# real ones (guarded: 10,680). The rule takes NO READING on them: the
# day is no jump day and its gap stays out of the trailing σ. The cap =
# the widest daily limit of the instrument's board + a rounding margin;
# None = no limit. The ETF pair is already adjusted (PRICE_SOURCE's
# adjustment join), so its cap only catches a MISSED split / 折算 event.
# The three gap / EMA6 rules keep the shared prep's unguarded gauge.
NO_JUMP_MOVE_CAP: dict = {
    "index": None,              # an index has no daily limit — never capped
    "etf": 0.215,               # the widest ETF limit is 20% (科创 / 创业板 ETFs)
    "stock": 0.11,              # the main boards' 10%
    "stock_20": 0.215,          # 创业板 30xxxx + 科创板 68xxxx
    "stock_30": 0.315,          # 北交所 92xxxx / 8xxxxx / 4xxxxx
}
NO_JUMP_STOCK_20_PREFIXES = ("30", "68")
NO_JUMP_STOCK_30_PREFIXES = ("92", "8", "4")
# THE 2-YEAR AUDIT that set the bar (2026-12-13; the study
# temp_scripts/no_jump_study_2026-12-13.py + its .out.txt / .json on the
# frame temp_scripts/no_jump_cache_2026-12-13.py built — the rule's own
# SHIPPED close gauge (the ex-rights guard above, then the trailing 2Y
# σ) over the three NIGHTLY scopes: 523 indices, 2,521 ETFs, the 355
# important stocks; window 2024-12-11..2026-12-11; the record below is
# the guarded gauge's — the pre-guard read stays in the study's
# *_unguarded.* outputs, the same bar, the stock scope's figures a
# hair different). THE SELECTION RULE was fixed BEFORE the table was
# read: the bar is the SMALLEST candidate whose jump days stay within the
# no-action rarity budget (<= 3% of the measurable days — the signal
# tier's NO_ACTION_MAX_SHARE) in every scope AND whose near-extreme rate
# within NO_JUMP_NEAR_DAYS rows is at least DOUBLE the same-window base
# rate in every scope. 3.5σ and 4.0σ clear the clustering leg (x3.0..3.5
# and x3.8..4.3) but flag 3.5..4.8% and 2.3..3.5% of the days — the
# stock scope sits over the budget at both; 4.5σ is the first bar under
# it everywhere (1.6..2.6%) with the lift x4.6..5.2. (On the former
# 1-year σ the same rule read 4.0σ — the 2Y σ is the less reactive
# norm, so a reading beyond it is the purer shock and the bar moves up
# half a σ.)
NO_JUMP_AUDIT: dict = {
    "window_start": "2024-12-11",
    "window_end": "2026-12-11",
    "window_years": 2,
    "rarity_max": 0.03,
    "near_days": 5,
    "lift_min": 2.0,
    # the sweep — POOLED over the three scopes: share of days flagged,
    # the near-extreme rate within 5 rows vs the base rate
    "sweep": (
        {"bar": 2.0, "share": 0.1482, "near": 0.697, "base": 0.415},
        {"bar": 2.5, "share": 0.0927, "near": 0.597, "base": 0.286},
        {"bar": 3.0, "share": 0.0602, "near": 0.518, "base": 0.200},
        {"bar": 3.5, "share": 0.0405, "near": 0.460, "base": 0.142},
        {"bar": 4.0, "share": 0.0278, "near": 0.413, "base": 0.102},
        {"bar": 4.5, "share": 0.0197, "near": 0.370, "base": 0.075},
        {"bar": 5.0, "share": 0.0141, "near": 0.337, "base": 0.055},
        {"bar": 6.0, "share": 0.0075, "near": 0.285, "base": 0.030},
    ),
    # at the chosen bar, per nightly scope
    "scopes": (
        {"sec_type": "index", "jump_days": 3571, "share": 0.0156,
         "near": 0.325, "base": 0.064, "lift": 5.08},
        {"sec_type": "etf", "jump_days": 8228, "share": 0.0195,
         "near": 0.339, "base": 0.074, "lift": 4.55},
        {"sec_type": "stock", "jump_days": 4380, "share": 0.0261,
         "near": 0.465, "base": 0.090, "lift": 5.20},
    ),
    # the near-extreme ladder at the chosen bar (pooled)
    "horizons": (
        {"rows": 1, "near": 0.126, "base": 0.017},
        {"rows": 2, "near": 0.212, "base": 0.033},
        {"rows": 3, "near": 0.264, "base": 0.048},
        {"rows": 5, "near": 0.370, "base": 0.075},
        {"rows": 10, "near": 0.479, "base": 0.133},
    ),
    # STABILITY — the lift (near rate within 5 rows vs the SAME year's
    # base rate) in every calendar year 2020..2026: it clears x3.5 in
    # all 21 scope-years (the weakest: etf 2026 x3.5)
    "per_year_lift": {
        "index": (4.0, 10.2, 4.7, 24.8, 11.7, 5.2, 4.3),
        "etf": (7.9, 9.4, 7.7, 21.9, 9.8, 6.6, 3.5),
        "stock": (4.9, 4.8, 7.6, 11.0, 6.3, 4.6, 5.6),
    },
    # THE COST OF ACTING on a jump day (the audit window; the tier's
    # forward blend, sign-aligned to a BUY) — the honest asymmetry: the
    # next extreme's direction is a coin flip (44..54% the same way), and
    # BUYING a DOWN jump measured POSITIVE in every scope (the signal
    # tier's standing rule — sharp falls revert; the big-drop days are
    # the measured BUY edge; on stocks the up jumps read positive too at
    # a coin-flip hit rate). The rule stays direction-neutral as
    # defined; this record is the measured evidence on its rule row
    "cost_of_acting": (
        {"sec_type": "index", "direction": "up", "n": 1505,
         "dir_ave_pct": -0.364, "hit_rate": 0.512},
        {"sec_type": "index", "direction": "down", "n": 1874,
         "dir_ave_pct": 1.513, "hit_rate": 0.664},
        {"sec_type": "etf", "direction": "up", "n": 3572,
         "dir_ave_pct": -1.065, "hit_rate": 0.467},
        {"sec_type": "etf", "direction": "down", "n": 3501,
         "dir_ave_pct": 0.814, "hit_rate": 0.612},
        {"sec_type": "stock", "direction": "up", "n": 2751,
         "dir_ave_pct": 1.166, "hit_rate": 0.505},
        {"sec_type": "stock", "direction": "down", "n": 1584,
         "dir_ave_pct": 0.955, "hit_rate": 0.523},
    ),
}

# --- THE NO-ACTION RULES (sub types 6604-6609, 2026-12-13, user-directed
# "about no jump in custom analysis signals, study and add history 5d or
# more day ema5 and ohlc and close to close gap as prior knowledge to make
# no action decision, such as already observed large rise/falls in earlier
# days, also study to improve the no action rules to increase more
# actions; also study only what usually no action rules should be, then
# implement as sub signal rules in custom signals") ---------------------
# WHAT THE SHIPPED no_jump RULE BLOCKED: both sides of EVERY jump day,
# direction-neutral. THE PRIOR KNOWLEDGE the study read on each jump day
# (temp_scripts/no_action_prior_study_{1_jump,1b_states,2_states,
# 3_decision,3b_final,3c_participation,3d_cross,3e_table,3f_record}.py +
# their .out.txt, on the caches no_action_prior_cache_2026-12-13.py built
# over the three NIGHTLY scopes, 2020-01..2026-12-11, 2.42M rows — the
# production prep replayed; "ema5" is the tier's existing EMA6,
# user-directed "let do ema6 or ma5" — the MA5 twin reproduced every
# reading):
#   m        the EARLIER DAYS' OWN MOVE — the precomputed EMA6 over the
#            PRIOR 5 traded rows (the jump day excluded): (close[T-1] -
#            EMA6[T-6]) / close[T-1]; a large fall observed <= -4%, a
#            large rise observed >= +4% (the reading is the same on a
#            10- and a 20-row window);
#   turnover the day's amount over its own PRIOR 252-row mean (the day
#            excluded) — a volume climax >= 3x, an un-participated day
#            < 1.6x;
#   breadth  (etf) the share of the universe's codes jumping the SAME way
#            that date — a LONE jump under 5% (the market did not join),
#            a JOINED one at or over it.
# THE DECISION RULE was fixed BEFORE the cross-tab was read
# (no_action_prior_lib3.Reader.verdict): a side is blocked on a day-state
# only where its action LOSES — >= 5 of the six lenses (row mean / row hit
# / DATE-EQUAL mean / the <= 2022 half / the >= 2023 half / >= 2/3 of the
# measurable years), BOTH time halves agreeing, a material >= 30bp
# date-equal edge, >= 20 distinct dates — and the other side is then FREE;
# anything less stays under the neutral both-sided no_jump. A line ships
# only if it also holds at its neighbouring bars (the two etf cells whose
# halves flipped with the bar were left neutral). The outcome: the
# sign-aligned forward blend, each (scope, date) counting once.
# THE TABLE (first match wins; every jump day lands in exactly one):
#   index  UP   · turnover >= 3x    -> no_climax_buy      (a blow-off)
#          UP   · turnover <  3x    -> no_breakout_sell   (it continues)
#          DOWN · turnover <  1.6x  -> no_capitulation_sell (reverts)
#          DOWN · m <= -4           -> no_capitulation_sell (reverts)
#   etf    LONE · UP, or DOWN after a large rise -> no_lone_jump_buy
#          LONE · DOWN, no large rise           -> no_capitulation_sell
#          JOINED · DOWN                        -> no_capitulation_sell
#          JOINED · UP, no large rise           -> no_breakout_sell
#   stock  UP                      -> no_breakout_sell
#          DOWN · m <= -4           -> no_capitulation_sell
#   etf, a NON-jump day whose close sits >= 3% below its EMA6 ->
#          no_panic_sell (the usual rule beyond the jump day: ETFs revert
#          to their short average — BUY pays all six lenses, +77bp
#          date-equal, both halves; on index the >= 2023 half collapses to
#          the drift and on stock the state IS the stock drift (no
#          increment), so it ships on etf only).
# A day with NO reading (no turnover history, a NULL EMA6, no breadth —
# a narrowed run without the universe frame) selects nothing and stays
# under no_jump. THE HONEST NEGATIVES — never re-propose as marks: "don't
# chase a run-up" is FALSE on ordinary days (after an observed large rise
# buying PAYS all six lenses on index and etf — the move continues); the
# days right after a jump and a compressed prior path are no both-sided
# no-action state in any scope.
# THE EFFECT on the jump days: marks 71,248 -> 43,029 (-39.6%) — index
# 17,426 -> 10,872, etf 32,522 -> 18,287, stock 21,300 -> 13,870 — every
# freed action positive in both halves (the freed BUYs +29..+130bp
# date-equal, the freed SELLs +50..+227bp); the etf panic rule adds
# 31,220 NO SELL rows on non-jump days.
NA_PRIOR_DAYS = 5             # the earlier days' own move: EMA6 vs its
                              # value this many traded rows back, the
                              # PRIOR rows (the jump day excluded)
NA_PRIOR_FALL_PCT = -4.0      # a large FALL observed in them (m <= this)
NA_PRIOR_RISE_PCT = 4.0       # a large RISE observed in them (m >= this)
NA_TURNOVER_WINDOW = 252      # the day's amount vs its own PRIOR
NA_TURNOVER_MIN_PERIODS = 60  # 252-row mean (the day excluded; NaN under
                              # the min finite readings = no reading)
NA_CLIMAX_TURNOVER_X = 3.0    # index: an UP jump on >= this x its own
                              # normal amount is a volume-climax blow-off
NA_LIGHT_TURNOVER_X = 1.6    # index: a DOWN jump on < this x is an
                              # un-participated drop (it reverts)
NA_LONE_SHARE_MAX = 0.05      # etf: a LONE jump — under this share of
                              # the universe's codes jump the same way
NA_LONE_MIN_UNIVERSE = 50     # ... the breadth is a reading only over at
                              # least this many codes present that date (a
                              # narrowed frame without the universe reads
                              # nothing — the day stays under no_jump)
NA_PANIC_BELOW_EMA_PCT = -3.0  # etf: a NON-jump day whose close sits this
                              # far below its EMA6 (in %)
NO_ACTION_MIN_FIRES = 10      # the one-sided rules' informational validity
                              # reading: the DECLINED action's cost over at
                              # least this many measured marked days
NO_ACTION_STUDY: dict = {
    "window_start": "2020-01-02",
    "window_end": "2026-12-11",
    "resolution_rule": (
        "a side is blocked on a day-state only where its action LOSES — "
        ">= 5 of the six lenses (row mean, row hit, date-equal mean, the "
        "<= 2022 half, the >= 2023 half, >= 2/3 of the measurable years), "
        "both time halves agreeing, a material >= 30bp date-equal edge, "
        ">= 20 distinct dates; the other side is then free; anything less "
        "stays under the neutral both-sided no_jump; a line ships only if "
        "it holds at its neighbouring bars too"),
    # the DECLINED action's sign-aligned forward blend on the line's own
    # days (negative = it lost): n / dates, row bp / DATE-EQUAL bp / hit
    # rate, the <= 2022 and >= 2023 halves in bp, how many of the six
    # lenses said it lost; the no_jump rows carry the BUY's reading of
    # the neutral remainder (its SELL is the negation; both sides stay
    # blocked — no halves, no legs)
    "cells": (
        {"sec_type": "index", "rule": "no_climax_buy", "n": 1552,
         "dates": 155, "dir_ave_bp": -235.4, "deq_bp": -51.6,
         "hit_rate": 0.2887, "h1_bp": -113.7, "h2_bp": -33.5,
         "legs_lost": 6},
        {"sec_type": "index", "rule": "no_breakout_sell", "n": 2939,
         "dates": 340, "dir_ave_bp": -272.3, "deq_bp": -29.4,
         "hit_rate": 0.3297, "h1_bp": -8.0, "h2_bp": -44.0,
         "legs_lost": 6},
        {"sec_type": "index", "rule": "no_capitulation_sell", "n": 1875,
         "dates": 170, "dir_ave_bp": -244.4, "deq_bp": -40.9,
         "hit_rate": 0.2816, "h1_bp": -18.1, "h2_bp": -64.8,
         "legs_lost": 6},
        {"sec_type": "index", "rule": "no_jump", "n": 2155, "dates": 178,
         "dir_ave_bp": 51.8, "deq_bp": -31.3, "hit_rate": 0.5471},
        {"sec_type": "etf", "rule": "no_lone_jump_buy", "n": 5790,
         "dates": 1248, "dir_ave_bp": -154.7, "deq_bp": -227.5,
         "hit_rate": 0.3791, "h1_bp": -287.6, "h2_bp": -182.0,
         "legs_lost": 6},
        {"sec_type": "etf", "rule": "no_capitulation_sell", "n": 5395,
         "dates": 581, "dir_ave_bp": -119.5, "deq_bp": -85.0,
         "hit_rate": 0.3811, "h1_bp": -105.1, "h2_bp": -67.1,
         "legs_lost": 6},
        {"sec_type": "etf", "rule": "no_breakout_sell", "n": 1791,
         "dates": 31, "dir_ave_bp": -279.5, "deq_bp": -130.5,
         "hit_rate": 0.3238, "h1_bp": -56.1, "h2_bp": -148.3,
         "legs_lost": 5},
        {"sec_type": "etf", "rule": "no_jump", "n": 2026, "dates": 22,
         "dir_ave_bp": -28.2, "deq_bp": -68.1, "hit_rate": 0.4294},
        {"sec_type": "etf", "rule": "no_panic_sell", "n": 26960,
         "dates": 1136, "dir_ave_bp": -80.2, "deq_bp": -77.4,
         "hit_rate": 0.4302, "h1_bp": -91.6, "h2_bp": -64.3,
         "legs_lost": 6},
        {"sec_type": "stock", "rule": "no_breakout_sell", "n": 6934,
         "dates": 1183, "dir_ave_bp": -94.7, "deq_bp": -111.9,
         "hit_rate": 0.5164, "h1_bp": -117.7, "h2_bp": -107.6,
         "legs_lost": 5},
        {"sec_type": "stock", "rule": "no_capitulation_sell", "n": 461,
         "dates": 168, "dir_ave_bp": -179.5, "deq_bp": -49.9,
         "hit_rate": 0.3883, "h1_bp": -43.6, "h2_bp": -53.7,
         "legs_lost": 6},
        {"sec_type": "stock", "rule": "no_jump", "n": 3210, "dates": 820,
         "dir_ave_bp": 55.1, "deq_bp": 20.5, "hit_rate": 0.4897},
    ),
    "negatives": (
        "don't chase a run-up — FALSE on ordinary days: after an observed "
        "large rise buying pays on all six lenses on index and etf",
        "don't panic-sell on index — the >= 2023 half collapses to the "
        "non-jump drift; on stock the state is the stock drift",
        "the days right after a jump and a compressed prior path — no "
        "both-sided no-action state in any scope",
        "an etf JOINED up jump after a large rise — its halves flip with "
        "the breadth bar: left under the neutral no_jump",
    ),
}

# THE CONFLICT STUDY (2026-12-16, the two conflict rules' measured record;
# temp_scripts/custom_noaction_missed_study_2026_12_16.py + its three
# .out.txt files — the positive rules' FIRED populations over the shared
# 2026-12-13 study caches, the DECLINED action's SIGN-ALIGNED forward
# blend, the same six lenses and the same pre-registered resolution rule
# as NO_ACTION_STUDY; the pooled cells below are what the shipped rule
# marks — the three positive rules' fired rows of the declined action).
# The state: the day carries an OPPOSITE-side REGULAR-family signal
# (the compounding study's cancel lens — "a trigger measured with an
# opposite-side signal present is worse in 26 of 28 family-sides").
# The marked cohorts fail their own side's gate everywhere; the KEPT
# populations measure positive everywhere (buy +48/+38/+58bp, sell
# +26/+17/+32bp row on index/etf/stock — the marks are the late/
# conflicted tail, not the rule).
# Shares exceed the standalone tier's 3% family budget by design — the
# custom tier's marks are day-state overlays (no_panic_sell's precedent),
# not rarity marks; the pooled share rides each cell below.
NO_ACTION_CONFLICT_STUDY: dict = {
    "window_start": "2020-01-02",
    "window_end": "2026-12-11",
    "resolution_rule": (
        "the same pre-registered rule as the prior-knowledge study: a "
        "side is blocked only where its action LOSES >= 5 of six lenses "
        "(row mean, row hit, date-equal mean, the <= 2022 half, the "
        ">= 2023 half, >= 2/3 of the measurable years), both halves "
        "agreeing, a material >= 30bp date-equal edge, >= 20 distinct "
        "dates; the state's neighbouring bar (the within-5-traded-rows "
        "window) reads directionally the same and diluted — the mark "
        "ships at the same-day grain"),
    "cells": (
        {"sec_type": "index", "rule": "no_conflict_buy", "n": 7759,
         "dates": 1000, "dir_ave_bp": -32.0, "deq_bp": -39.0,
         "hit_rate": 0.429, "h1_bp": -21.0, "h2_bp": -50.0,
         "legs_lost": 5},
        {"sec_type": "etf", "rule": "no_conflict_buy", "n": 6129,
         "dates": 1099, "dir_ave_bp": -46.0, "deq_bp": -40.0,
         "hit_rate": 0.414, "h1_bp": -35.0, "h2_bp": -43.0,
         "legs_lost": 6},
        {"sec_type": "stock", "rule": "no_conflict_buy", "n": 3600,
         "dates": 1221, "dir_ave_bp": -57.0, "deq_bp": -60.0,
         "hit_rate": 0.419, "h1_bp": -45.0, "h2_bp": -71.0,
         "legs_lost": 6},
        {"sec_type": "index", "rule": "no_conflict_sell", "n": 14863,
         "dates": 1319, "dir_ave_bp": -72.0, "deq_bp": -39.0,
         "hit_rate": 0.403, "h1_bp": -38.0, "h2_bp": -39.0,
         "legs_lost": 6},
        {"sec_type": "etf", "rule": "no_conflict_sell", "n": 11500,
         "dates": 1468, "dir_ave_bp": -96.0, "deq_bp": -85.0,
         "hit_rate": 0.368, "h1_bp": -93.0, "h2_bp": -80.0,
         "legs_lost": 6},
        {"sec_type": "stock", "rule": "no_conflict_sell", "n": 7809,
         "dates": 1484, "dir_ave_bp": -154.0, "deq_bp": -128.0,
         "hit_rate": 0.416, "h1_bp": -140.0, "h2_bp": -120.0,
         "legs_lost": 6},
    ),
    "negatives": (
        "the SAME-side co-fire is a CONFIRMATION, never a mark — a "
        "regular signal of the same side firing that day reads the "
        "custom fire BETTER everywhere (buy +82..+195bp row, sell "
        "+56..+95bp edge; the compounding study's steepening, control "
        "co_reg_same_day)",
        "the sell-side conflict state is the OPPOSITE-side regular BUY "
        "fire; its mirror — a regular SELL fire on a custom SELL day, "
        "same-side — reads the sell BETTER (+56..+95bp edge), so no "
        "same-side sell mark exists",
        "lateness states measured out on the fired populations — the "
        "20-row extreme age / the prev-5-row extreme distance / the "
        "trigger day's own move (day chase) / the same rule's same-side "
        "recency: flat to slightly negative, never >= 5 of six lenses at "
        "a material date-equal edge in more than one scope (consistent "
        "with NO_ACTION_STUDY's 'don't chase a run-up' negative)",
        "index open_close_gap BUY on a conflict day — 5 of six lenses "
        "(its <= 2022 half reads +9bp): the pooled index/etf/stock "
        "populations carry the rule",
        "the within-5-rows window dilutes everywhere (the same-day grain "
        "is the sharp one) — the mark ships at window 0",
    ),
}

# --- the CONFIDENCE TIERS + the deacceleration rule's TRIGGER ADJUSTMENTS
# (2026-12-12, user-directed "design confidence adjustment in regard to
# the rules ... the strength of curvature changes can boost/decrease
# signal confidence, also, if prev slope is steep, on turning/
# deacceleration can also boost signal confidence, study the rule
# semantic and make adjustment ... should populate quite some num of
# signals not less than 20% of the current rules"). The study
# (temp_scripts/simple_conf_study_*.py — 2.42M rows over the three
# NIGHTLY scopes: 523 indices, 2,521 ETFs, the 355 important stocks;
# outcome = the sign-aligned forward blend; every threshold below was
# picked on a <=2022 / >=2023 time split AND its sign on all three
# sec_types, never on the pooled mean alone).
#
# THE TRIGGER ADJUSTMENTS (the ema6_slope_deacceleration rule only —
# the two gap rules KEEP their triggers: no slice of theirs is robustly
# better in their defined (fade) direction, so they keep 100% of their
# fires and the confidence alone reports the measured edge):
#   BUY   fires only after a REAL recent decline — the 5-day EMA6 move
#         <= -DEACC_BUY_DROP_MIN_PCT (the decline the turn happens in
#         must have dropped); keeps 39.5% / 37.4% / 49.9% of the
#         pre-change buy fires on index / etf / stock — the dropped
#         slice (a drop under 2%) measured the bare drift;
#   SELL  does NOT fire on the rollover of an EXTENDED rally — the
#         10-day EMA6 move >= DEACC_SELL_EXT_BAR_PCT — unless the climb
#         is a vertical SPIKE (its stretch slope >= DEACC_SPIKE_SLOPE_Z
#         in its own trailing sigma); keeps 78.6% / 78.4% / 65.0% of the
#         pre-change sell fires — the dropped slice measured -50 / -70
#         / -50bp on index / etf / stock, negative in BOTH time halves
#         on every sec_type.
#
# THE CONFIDENCE of a fire = the MEASURED MFE20 of its TIER in basis
# points — the tier's mean MAX FAVORABLE EXCURSION within 20 traded
# rows (the best close in the signal's direction over the next 20
# sessions, sign-aligned: a buy reads its best RISE, a sell its best
# DROP) x 100, per sec_type (2026-12-13, user-directed "the signal
# confidence scores are too low, if there is a trigger, should be at
# least be greater than 1.0%" -> the MFE20 basis on EVERY tier). The
# 2026-12-12 basis (the tier's mean sign-aligned forward blend — the
# expected P&L of acting) measured these simple rules' edges at
# -110..+220bp with 48% of the fires recording the silent-band 0 and
# only 2.2% above 1.0% (on the rules' populations of that day); the
# MFE20 basis measures what the setup TYPICALLY OFFERS — every tier
# reads 192..1,158bp, so every trigger sits above the 1.0% bar BY
# MEASUREMENT, never by a floor (first temp_scripts/
# custom_conf_mfe_ladders.py on the 2026-12-12 study caches — the SAME
# fires + tiers, only the outcome column changes blend -> MFE20;
# RE-MEASURED the same day by temp_scripts/custom_rule_impl_ladders.py
# once the RULE STUDY below changed what fires — the new engine's own
# fires + tiers on a fresh fetch of the three nightly scopes, the same
# convention: the thin-cell (< 1,000 fires) pooled shrink and the
# per-sec_type cells follow study 11's verbatim). The signed blend
# edge stays the MEASURED RECORD on the rule rows (config.
# CONF_EDGE_BP — a negative figure = the tier measured AGAINST the
# action; read the edge beside the confidence: the confidence is the
# offered move, the edge is whether acting on it paid). No MFE tier
# can be negative, so the 2026-12-12 NO BUY / NO SELL reject semantics
# never fire under this basis — the signed record that drove them
# rides CONF_EDGE_BP on the rule row. NOT a gate: every tier of an
# adjusted rule fires. The ladders ride config.CONF_BP (per rule side
# x tier x sec_type).
#
# HOW CONF_BP WAS MEASURED (the 2026-12-12 harness, re-read 2026-12-13:
# temp_scripts/simple_conf_study_10_engine_ladders.py + _11_final.py
# built the cache on this engine's own features — every strength
# feature verified against a brute-force gathered-window host
# recomputation, 0 mismatches on the three nightly scopes;
# temp_scripts/custom_conf_mfe_ladders.py measured the MFE20 outcome
# on it; the re-measure runs the production rules themselves, whose
# fires were first checked against the rule study's final masks — 0
# missing / 0 extra on every rule side of every scope): the value is
# the tier cell's OWN mean over the fires whose 20-row forward is
# realized, EXCEPT a cell with fewer than 1,000 such fires, which
# takes the POOLED tier value (all three sec_types). Reading the
# ladders:
#   deacc BUY   monotone along BOTH axes on index / etf — the deeper
#               the 5-day drop and the fuller the turn, the higher;
#               the crash band's full turn is the strongest class
#               (every sec_type under 1,000 fires, takes the pooled
#               +1,125bp; the crash band's partial turn +858 / +847 /
#               +1,158); stock follows except its deep-band full turn
#               (thin on every sec_type — the pooled +757bp sits under
#               stock's own deep partial turn +875);
#   deacc SELL  the established rollover offers the narrowest (+405 /
#               +414 / +586), the steep-spike full turn the widest
#               (+732 / +779 / +944), the partial turn and the young
#               full turn sit between (+505 / +511 / +754 and +443 /
#               +440 / +611);
#   the gap rules' ladders keep the 2026-12-12 shape with the MFE
#               outcome: the ema6_slope_gap buys RISE with the stretch
#               (369 -> 618 index, 366 -> 537 etf; a longer falling
#               stretch offers more), the sells FALL with it (353 ->
#               192 index, 316 -> 206 etf — the longer the rising
#               stretch, the less it gives back within the month),
#               open_close_gap roughly flat +368..+844.
# The signed-edge record under the SAME cells (CONF_EDGE_BP, the
# ABSOLUTE forward blend — NOT the drift-adjusted excess the rule
# study's table below quotes; re-measured with the ladders): the deacc
# BUY edges are POSITIVE on every tier (+36..+297 — the mild band's
# partial turn measured -18 / -20 on index / etf before the rule
# study, +36 / +38 after it); the deacc SELL reads -2..+142 on index /
# etf (only its established etf cell touches negative) but EVERY stock
# tier negative (-5..-41); the ema6_slope_gap sells are negative on
# every tier (0..-102 — the fade direction is measured out) with its
# buys mixed (-17..+43); the open_close_gap buys run +15..+44 except
# the thin 16d+ tier (-30 pooled), its sells +17 / +9 on the 5-day
# tier of index / etf and negative everywhere else (-15..-53).
DEACC_BUY_DROP_MIN_PCT = 2.0   # the BUY trigger's recent-drop floor: the
                              # 5-day EMA6 move must be <= -2%
DEACC_BUY_DROP_BANDS_PCT = (4.0, 6.0)   # the BUY ladder's drop bands:
                              # mild 2..4 / deep 4..6 / crash 6+ (% — the
                              # crash band is the strong one: its full
                              # turn measured +220bp pooled, +190..+292
                              # on each sec_type)
DEACC_SELL_YOUNG_BAR_PCT = 2.0  # the SELL ladder's young-climb bar: a
                              # 10-day EMA6 move below it is a YOUNG
                              # climb; 2..4% without a spike an
                              # ESTABLISHED climb; a spike with at
                              # least this move the steep-spike class
DEACC_SELL_EXT_BAR_PCT = 4.0    # the SELL trigger's EXTENDED-rally bar:
                              # at/above it the rollover does not sell
                              # (unless the climb is a spike)
DEACC_SPIKE_SLOPE_Z = 2.0      # the vertical-spike bar: the stretch's
                              # mean slope in its OWN trailing sigma
SLOPE_SIG_WINDOW = 510         # the slope's trailing sigma (the steep-
SLOPE_SIG_MIN_PERIODS = 60     # ness gauge's construction — the same
                               # window / warm-up as the σ gap gauges,
                               # both the trailing 2y since the
                               # 2026-12-13 user-directed std-lookback
                               # restudy; SHIFTED one row)
STRETCH_SLOPE_MAX_DAYS = 6     # the stretch's mean slope reads its LAST
                              # <= 6 days (a capped window: whole-frame
                              # shifted cumulative sums, no variable
                              # gather — the cudf-dtypes boundary rule)

# --- THE 2026-12-13 RULE STUDY — the trigger conditions ADDED after the
# "many signals not evidently good" restudy (user-directed "study
# improvements such as for curvature, ok to add 1 skip day as tolerance,
# or there is observed large close to close drop/rise, study more to
# loosen/tighten rules by adding more conditions to improve signal
# performance, however, should keep roughly the same num of signals
# within 20% signal count changes"). The study
# (temp_scripts/custom_rule_study_*.py — the production prep replayed
# over the three NIGHTLY scopes, 2.42M rows, the outcome the
# sign-aligned forward blend BEYOND each sec_type's own drift in bp;
# every bar below was measured on the CURRENT σ definition — the
# trailing 2y window — and held on BOTH time halves (fires <= 2022 /
# >= 2023) and on all three sec_types). The table (excess bp of the
# fires whose 20d forward is realized; count = ALL fires before ->
# after — every rule side and every scope inside the +/-20% band):
#
#   ema6_slope_deacceleration
#     SELL   +15.3 -> +20.8bp   151,949 -> 156,184  x1.03
#           LOOSEN the 1-skip tolerant stretch (a non-conforming day
#           inside the prev run: +38.7k fires at +26bp); TIGHTEN the
#           close-to-close bar (a body-only big day measured +3bp —
#           dropped);
#     BUY    +11.0 -> +54.3bp    89,586 ->  77,930  x0.87
#           LOOSEN the turn on the day BEFORE the trigger too (a strict
#           stretch only: +43.5k fires at +53bp); TIGHTEN the 10-day
#           drop floor + the close-position bar (the dropped slices
#           measured -17 / -21 / -29bp); the 1-skip tolerance counts
#           only with the turn ON the trigger day (the day-before turn
#           over a PAUSED stretch measured -38bp);
#   ema6_slope_gap        SELL  -22.4 -> -15.4bp  x0.85
#                         BUY   -15.1 -> -10.3bp  x0.86
#   open_close_gap        SELL   -1.7 ->  +5.5bp  x0.84
#                         BUY    +3.9 -> +11.2bp  x0.85
#           the two gap rules' TRIGGER-DAY DROP conditions (TRIG_*
#           below — the buys' close position, the sells' turnover).
#           They stay the weak pair: a quiet day inside a trend stretch
#           is a CONTINUATION pattern, and no drop inside the 20% budget
#           reaches a positive excess on ema6_slope_gap (the deep-
#           discount slice that pays keeps only 15..26% of its fires).
EMA6_DEACC_SKIP_DAYS = 1       # the prev stretch's SKIP tolerance: the
                              # >= 2 conforming days may wrap ONE
                              # non-conforming day (a pause inside the
                              # run). 0 = the strict consecutive run;
                              # the engine implements 0 and 1 only
EMA6_DEACC_SELL_CC_BAR = 1.0   # sigma units: the SELL's trigger day must
                              # ALSO move beyond this bar CLOSE-TO-CLOSE
                              # (|close - prev close| / its own σ) — a big
                              # open-to-close body alone is no rollover
EMA6_DEACC_BUY_TURN_LAG = 1    # the BUY's curvature turn may sit this
                              # many rows BEFORE the big-gap day (0 = on
                              # the trigger day only) — the day-before
                              # turn is accepted over a STRICT prev
                              # stretch only
DEACC_BUY_DROP10_MIN_PCT = 3.0  # the BUY's 10-day EMA6 drop floor: the
                              # move must be <= -3% (the turn must
                              # happen in a decline that dropped)
DEACC_BUY_CLOSE_POS_MAX = 0.85  # the BUY's trigger day must NOT close in
                              # the top 15% of its day's range:
                              # (close - low) / (high - low) < 0.85
TRIG_CLOSE_POS_MAX = 0.80      # the two gap rules' BUY trigger day must
                              # NOT close in the top 20% of its range
                              # (the episode's first quiet/narrow day
                              # decides — a failing one emits nothing)
TRIG_TURNOVER_MAX = 1.35       # the two gap rules' SELL trigger day's
                              # turnover must stay under 1.35x its own
                              # trailing TURNOVER_MEAN_WINDOW-row mean —
                              # a volume spike on the quiet day is a
                              # continuation, not an exit (the house
                              # 252-row turnover-climax ratio measured
                              # far weaker: the two bases flag mostly
                              # different days)
TURNOVER_MEAN_WINDOW = 20      # rows of the turnover mean (the day
TURNOVER_MEAN_MIN_PERIODS = 10 # itself included; min finite readings —
                              # fewer = no reading, never a drop)
LEN_TIER_EDGES = (6.0, 11.0, 16.0)   # the stretch-length tiers the two
LEN_TIER_NAMES = ("5d", "6-10d", "11-15d", "16d+")   # gap rules'
                              # confidence reads: 5 | 6-10 | 11-15 | 16+
# the measured MFE20 ladder — bp per (rule kind, action, tier code,
# sec_type): the tier's mean MAX FAVORABLE EXCURSION within 20 traded
# rows x 100, sign-aligned (a cell under 1,000 fires takes the pooled
# value). The measurement harness: temp_scripts/
# custom_conf_mfe_ladders.py (2026-12-13) on the 2026-12-12 caches,
# re-measured the same day by temp_scripts/custom_rule_impl_ladders.py
# on the RULE STUDY's populations (the numbers below) — every tier
# clears the 1.0% (100bp) bar by measurement (lowest cell 192bp).
CONF_BP: dict[str, dict[str, tuple[dict[str, int], ...]]] = {
    "ema6_slope_deacceleration": {
        # BUY tiers 0..5: the 5-day drop band (mild 2..4 / deep 4..6 /
        # crash 6+, %) x the turn (partial / full)
        "buy": (
            {"index": 489, "etf": 491, "stock": 754},    # mild · partial
            {"index": 598, "etf": 560, "stock": 899},    # mild · full
            {"index": 553, "etf": 587, "stock": 875},    # deep · partial
            {"index": 757, "etf": 757, "stock": 757},    # deep · full
            {"index": 858, "etf": 847, "stock": 1158},   # crash · partial
            {"index": 1125, "etf": 1125, "stock": 1125},  # crash · full
        ),
        # SELL tiers 0..3 — the ORDERED ladder: established rollover (a
        # 2..4% climb, not a spike; any turn) < partial turn (a spike or
        # a young climb) < young climb · full turn < steep spike · full
        # turn
        "sell": (
            {"index": 405, "etf": 414, "stock": 586},    # established
            {"index": 505, "etf": 511, "stock": 754},    # partial turn
            {"index": 443, "etf": 440, "stock": 611},    # young · full
            {"index": 732, "etf": 779, "stock": 944},    # steep spike · full
        ),
    },
    "ema6_slope_gap": {
        # stretch-length tiers 0..3: 5 | 6-10 | 11-15 | 16+
        "buy": (
            {"index": 369, "etf": 366, "stock": 697},
            {"index": 436, "etf": 408, "stock": 698},
            {"index": 466, "etf": 393, "stock": 710},
            {"index": 618, "etf": 537, "stock": 737},    # index under 1,000
        ),
        "sell": (
            {"index": 353, "etf": 316, "stock": 581},
            {"index": 331, "etf": 312, "stock": 579},
            {"index": 284, "etf": 240, "stock": 597},
            {"index": 192, "etf": 206, "stock": 245},    # stock under 1,000
        ),
    },
    "open_close_gap": {
        # stretch-length tiers 0..3: 5 | 6-10 | 11-15 | 16+
        "buy": (
            {"index": 426, "etf": 444, "stock": 779},
            {"index": 447, "etf": 485, "stock": 844},
            {"index": 605, "etf": 605, "stock": 605},    # every cell under
            {"index": 599, "etf": 599, "stock": 599},    # every cell under
        ),
        "sell": (
            {"index": 405, "etf": 410, "stock": 631},
            {"index": 368, "etf": 373, "stock": 655},
            {"index": 391, "etf": 391, "stock": 391},    # every cell under
            {"index": 394, "etf": 394, "stock": 394},    # every cell under
        ),
    },
}

# the SIGNED-EDGE record — the tier's mean sign-aligned forward blend x
# 100 on the SAME cells (the ABSOLUTE blend, not drift-adjusted; the
# 2026-12-12 study 11 numbers rode here until the 2026-12-13 rule
# study changed the populations — re-measured the same day by
# temp_scripts/custom_rule_impl_ladders.py, the same cells + thin-cell
# pooling as CONF_BP). Kept on every rule row's confidence tiers
# (`edge_bp`) beside the MFE confidence: a negative figure = the tier
# measured AGAINST the action (the confidence reports the move the
# setup offered, the edge reports whether acting on it paid on
# average). NOT the recorded confidence.
CONF_EDGE_BP: dict[str, dict[str, tuple[dict[str, int], ...]]] = {
    "ema6_slope_deacceleration": {
        "buy": (
            {"index": 36, "etf": 38, "stock": 44},      # mild · partial
            {"index": 76, "etf": 70, "stock": 64},      # mild · full
            {"index": 39, "etf": 50, "stock": 60},      # deep · partial
            {"index": 87, "etf": 87, "stock": 87},      # deep · full (thin)
            {"index": 177, "etf": 114, "stock": 109},   # crash · partial
            {"index": 297, "etf": 297, "stock": 297},   # crash · full (thin)
        ),
        "sell": (
            {"index": 0, "etf": -2, "stock": -41},      # established
            {"index": 24, "etf": 18, "stock": -39},     # partial turn
            {"index": 22, "etf": 21, "stock": -16},     # young · full
            {"index": 72, "etf": 142, "stock": -5},     # steep spike · full
        ),
    },
    "ema6_slope_gap": {
        "buy": (
            {"index": -17, "etf": 0, "stock": 19},
            {"index": -7, "etf": -14, "stock": 17},
            {"index": 28, "etf": -15, "stock": 42},
            {"index": 43, "etf": 43, "stock": 40},      # index under 1,000
        ),
        "sell": (
            {"index": -4, "etf": -4, "stock": 0},
            {"index": -19, "etf": -32, "stock": -24},
            {"index": -53, "etf": -79, "stock": -21},
            {"index": -76, "etf": -102, "stock": -91},  # stock under 1,000
        ),
    },
    "open_close_gap": {
        "buy": (
            {"index": 25, "etf": 15, "stock": 33},
            {"index": 15, "etf": 33, "stock": 44},
            {"index": 38, "etf": 38, "stock": 38},      # every cell under
            {"index": -30, "etf": -30, "stock": -30},   # every cell under
        ),
        "sell": (
            {"index": 17, "etf": 9, "stock": -15},
            {"index": -16, "etf": -22, "stock": -25},
            {"index": -53, "etf": -53, "stock": -53},   # every cell under
            {"index": -48, "etf": -48, "stock": -48},   # every cell under
        ),
    },
}

# the forward-blend evidence (the signal tier's fixed blend — weights
# over 0/3/5/10/20d close returns; the informational dir_ave basis).
# Imported from the signals config so ONE blend definition serves both
# tiers; falls back to the literal grid if that import path changes.
FORWARD_BLEND_DAYS = (0, 3, 5, 10, 20)
FORWARD_BLEND_WEIGHTS = (0.10, 0.15, 0.50, 0.15, 0.10)

ANALYSIS_NAME = "custom"
ANALYSIS_DESCRIPTION = (
    "The CUSTOM rules tier (2026-12-10; cell migration 2026-12-11): "
    "lightweight signal rules with their own table pair "
    "(analysis_signals.custom_rules + custom_signals), fired as "
    "defined — one rule CELL per (code, sub type, trend, pooled "
    "regime, action), the fire-day trend splitting the measured "
    "population and is_valid restating the signal tier's side bar "
    "informationally (never a gate). Rules: open_close_gap (buy a "
    "small-body day after a >=5-day 60%-down stretch, sell the up "
    "mirror; the cutoff = the stretch's first day), ema6_slope_gap "
    "(2026-12-11 as ma5_slope_gap; EMA6 + rename 2026-12-12 — sell a "
    "narrow-gap day (<0.4σ) after a >=5-day consistent rising-EMA6-"
    "slope stretch, buy the falling mirror; the cutoff = the "
    "stretch's first day; since the 2026-12-13 rule study both gap "
    "rules' first quiet/narrow day must pass a trigger-day condition — "
    "the BUY day closes below 80% of its range, the SELL day's turnover "
    "stays under 1.35x its trailing 20-row mean; a failing day emits "
    "nothing) and ema6_slope_deacceleration (2026-12-12 "
    "as the SELL-ONLY ema6_slope_drop; renamed + given the BUY mirror "
    "the same day — the turn sub rule ema6_slope_turn 6602 REMOVED "
    "the same day — the big-gap trigger: after a >=2-day stretch of "
    "EMA6 slope ABOVE (sell) / BELOW (buy) its own trailing 255-row "
    "average (min 60, shifted 1 — the day's own slope never enters "
    "its own average), the day whose gap reading exceeds 1.0σ and "
    "whose curvature (the slope's own one-row change) has turned "
    "AGAINST the stretch beyond a 0.002%-of-close noise floor fires "
    "— SELL the above-average climb's rollover (exit timing), BUY "
    "the below-average decline's deacceleration (reversal); an "
    "accelerating (curvature still with the stretch) or "
    "almost-unchanged (within-noise) day never fires; every "
    "qualifying day fires; the recorded signal is the trigger day's "
    "gap in σ units vs reference 1.0, excess positive; since the "
    "2026-12-12 study the BUY fires only after a real recent decline "
    "(the 5-day EMA6 move <= -2%) and the SELL skips the rollover of "
    "an extended rally (10-day EMA6 move >= 4%) unless the climb is a "
    "vertical spike; since the 2026-12-13 rule study the stretch "
    "tolerates one skipped day, the SELL's big day must also move > "
    "1.0σ close-to-close, and the BUY's turn may sit on the day before "
    "the big day over an unbroken stretch, with the 10-day EMA6 move "
    "<= -3% and the close below 85% of the day's range). Every fire's "
    "confidence is the MEASURED MFE20 "
    "(bp) of its strength tier (config.CONF_BP: the tier's mean max "
    "favorable excursion within 20 traded rows — the move the setup "
    "typically offers; the deacceleration BUY = the 5-day drop band x "
    "the turn's strength, its SELL = established < partial turn < "
    "young full < steep-spike full; the gap rules = the stretch "
    "length) — every tier measures 192..1,158bp so every trigger "
    "reads above 1.0% (2026-12-13 MFE20 basis, user-directed: a "
    "trigger's confidence should exceed 1.0%); the signed "
    "forward-blend edge stays the measured record on the rule row "
    "(config.CONF_EDGE_BP, re-measured on the rule study's "
    "populations 2026-12-13). The EMA6 "
    "is READ from stats.*_tech_stats.ema6 (the builds' precomputed "
    "typical EMA) — never recomputed. no_jump (2026-12-13, "
    "user-directed \"no action of sell nor buy if close to close has a "
    "large gap\") is the tier's NO-ACTION rule: a day whose "
    "close-to-close gap reads beyond 4.5σ (the CLOSE gauge alone, "
    "against the tier's trailing 2Y std) fires BOTH sides at a fixed "
    "negative confidence (NO BUY / NO SELL, never the inverse action); "
    "the bar was set by the 2-year audit — after a jump day the next "
    "extreme comes within 5 traded rows 37% of the time against a 7% "
    "base rate, in every calendar year 2020..2026 — and the rule row "
    "carries that audit, the security's own near-extreme evidence and "
    "the measured cost of acting on its jump days."
)
