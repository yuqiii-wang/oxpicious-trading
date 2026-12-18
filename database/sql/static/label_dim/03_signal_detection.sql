-- ============================================================================
--  static.label_dim seed — SIGNAL DETECTION vocabularies
--
--  The analysis_signals detection family and its cache: which family /
--  config grid entry produced a signal, the reversal action, and the
--  intermediate-result cache's tenant. Owning tables:
--  analysis_signals.signal_thresholds / history_signals / signal_curves,
--  analysis_signals.analysis_cache, live.live_signals (action),
--  analysis.oracle_signals (oracle_action — the hindsight oracle tier,
--  DECOUPLED from the rule tier).
-- ============================================================================

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- action: 0 buy (reversal up), 1 sell (down) — pairs with the
    -- excess-sign convention (sell <-> positive signal_excess);
    -- 2 wait (2026-10-13 as no_action; RENAMED 2026-10-16):
    -- signal_rules' observational outcomes — since 2026-10-19 the
    -- ungated VRP-declined twin only (the sample-starved wait era
    -- ended: under-floor cells trade at the starvation confidence
    -- scale instead)
    ('action',     0, 'buy',    0),
    ('action',     1, 'sell',   1),
    ('action',     2, 'wait',   2),
    -- debt_pb_rule (2026-12-13): the Short-Term Movs debt Policy Bound's
    -- event classes (analysis.debt_policy_bound.event_rule) — the
    -- episode-first HYSTERESIS machine on the yield−policy spread rank
    -- (temp_scripts/debt_policy_bound_density_study_2026-12-13.py):
    -- band_entry the top-zone entry (BUY, episode-first K=5),
    -- band_entry_deep an entry that OPENS at the deep tier (rank >= .95,
    -- the measured dy60 −27bp / marker-pct 86 grade), hyst_exit the
    -- hysteresis exit (SELL — the rank falls to <= .60 while held; the
    -- gap kills the whipsaw), deep_test the context marker for a fresh
    -- deep press while ALREADY held (BUY reading, stance-neutral; the
    -- treasury legs fire nothing — every CGB machine cell measured
    -- placebo-grade)
    ('debt_pb_rule', 0, 'band_entry',      0),
    ('debt_pb_rule', 1, 'band_entry_deep', 1),
    ('debt_pb_rule', 2, 'hyst_exit',       2),
    ('debt_pb_rule', 3, 'deep_test',       3),
    -- debt_ss_rule (2026-12-13): the Short-Term Movs debt Stock-Bond
    -- See-Saw's event classes (analysis.debt_seesaw_signal.event_rule)
    -- — the yield-high turn ladder + the driver's gated blow-off-floor
    -- rotation (temp_scripts/debt_seesaw_density_study_2026-12-13.py):
    -- high_turn the year-band turn (BUY — back inside the prior-252
    -- 10/90 band after >= 3 rows above it, +0.134%/event hit 91.3%),
    -- high_turn_deep the same day graded when the ended streak was >= 5
    -- rows above the 5/95 band (+0.177% hit 93.6%), high_turn_120 the
    -- quarter-band turn (+0.130%, 1.53 ev/y, every year 2020-26
    -- positive), blowoff_floor the driver's blow-off episode-first
    -- (K=5) in the yield's bottom-third zone with the see-saw gate on
    -- (c120 > 0.05 — −0.180%/event t −9.2). The deep-floor SELL grade
    -- measured OUT (weaker than its parent) and the SURGE tier is a
    -- 2026 loser — both recorded, neither shipped
    ('debt_ss_rule', 0, 'high_turn',       0),
    ('debt_ss_rule', 1, 'high_turn_deep',  1),
    ('debt_ss_rule', 2, 'high_turn_120',   2),
    ('debt_ss_rule', 3, 'blowoff_floor',   3),
    -- oracle_action (2026-11-19): the hindsight oracle tier's action
    -- vocabulary (analysis.oracle_signals.action). v2 pivot grammar
    -- (same-day refactor): 0 buy (an ORDER-5 local min — the +-5-row
    -- window minimum), 1 sell (a local max); 2 no_action was the v1
    -- era's explicit stand-down decision row (fluctuating path /
    -- failed long-horizon extremum gate) — decode-only now, v2 emits
    -- only 0/1. Its own domain (not the rule tier's 'action' 2=wait,
    -- whose observational semantics do not apply)
    ('oracle_action', 0, 'buy',       0),
    ('oracle_action', 1, 'sell',      1),
    ('oracle_action', 2, 'no_action', 2),
    -- signal_type: the analysis_signals detection family (converted
    -- 2026-10-10; registry order = pipeline order). Codes 3/4
    -- (options_wall / options_vix) RETIRED 2026-12-09 — the options
    -- signal families removed (user-directed) — and RECLAIMED
    -- 2026-12-15 by the options -> underlying study's re-designed
    -- families (docs/options_to_underlying_signal_study_2026-12-15.md:
    -- options_wall = the OBSERVATIONAL strike-wall breach flags,
    -- never a trade; options_vix = the vol-index panic rules)
    ('signal_type', 0, 'mov_rsi',  0),
    ('signal_type', 1, 'bollinger', 1),
    ('signal_type', 2, 'ma_cross', 2),
    ('signal_type', 3, 'options_wall', 3),
    ('signal_type', 4, 'options_vix', 4),
    -- momentum (2026-10-15): the log-return momentum family — value
    -- axis ln(1 + momentum) of analysis.mov_ave_momentum (fixed 5/20d
    -- anchors + the vol-adaptive short/mid/long lookbacks); bars are
    -- the per-code trailing percentile quantiles (self-adaptive
    -- multi-level: the nested 1/2/3% tail carving)
    ('signal_type', 5, 'momentum', 5),
    -- rf_break (2026-10-16): the roof/floor Donchian breakout family —
    -- the close crossing the PRIOR day's donchian-method roof/floor
    -- level (analysis.mov_ave_spreads_roof_floor_estimates, method 1);
    -- a structural-bar family (no percentile tail), regime-free with a
    -- trend split (the ma_cross precedent — the 2024-09-30 / 2026-10-15
    -- studies showed the cell grid starving exactly at the extreme
    -- (top, hot) / (bottom, calm) corners where these events land)
    ('signal_type', 6, 'rf_break', 6),
    -- hedge_pairs (2026-10-18): the long–long anti-correlated pair
    -- family — industry pair composites (code 'A~B', lexicographic)
    -- selected as offset-opposite by analysis_composites.
    -- industry_corr_benchmark_offsets, driven by the THREE source
    -- curves (two industry composite closes + the broad-market
    -- benchmark close): entry at broad-market drawdown lows with
    -- both legs at Bollinger-σ relative lows, the staged
    -- volatility-harvest exits on the pair ratio's z extremes
    -- (sell the relatively-high leg, then the laggard at its own
    -- high), and the market/regime stops
    ('signal_type', 7, 'hedge_pairs', 7),
    -- hp_rsi (2026-10-18, the two-layer merge): the hedge_pairs
    -- family's RSI-SOURCED ORCHESTRATION layer — the components'
    -- existing Short-Term-Movs rsi signal rules (REAL mov_rsi rows,
    -- signal_type 0, at the market + leg codes) are the SOURCE, and
    -- the hedge pairs layer orchestrates them into the portfolio
    -- rules (hp_entry_legs_rsi / hp_exit_mkt_high /
    -- hp_catchup_rsi_hi) stamped under THIS type at the pair
    -- codes; each row's portfolio_signal_rules group references the
    -- sourced mov_rsi rule ids it coordinates. The pair-native
    -- rules (harvest / stop / flip) stay under hedge_pairs 7.
    ('signal_type', 8, 'hp_rsi', 8),
    -- trend (2026-10-14, with the signal_rules redesign; rise/fall
    -- redefined 2026-10-15): the code's own trend classification in
    -- force for a rules cell — the PK member that makes rule_params
    -- per-PK (the same sub signal type measures asymmetric populations
    -- in different trends). Classified in-engine per code: top/bottom
    -- the price_vs_ma252 extremes beyond their own trailing-252d
    -- q90/q10 with matching slope; rise/fall the Wilder-RSI10
    -- RE-ENTRY episodes (fixed 50±12.5 momentum zones, <= 5-row
    -- re-entry absorb, the Kaufman net-change efficiency guard, and
    -- the DEEP-ANCHOR TURN:
    -- a deep RSI <=30/>=70 touch opens a 40-row window where the
    -- midline-50 re-cross with slope flips the trend — replaced the
    -- delayed price-vs-MA60 states); 5 unknown neither episode (RSI
    -- mid-band / warmup). 4 = the POOLED stamp of the sparse
    -- non-trend-split families' rule rows (the regime 'all'
    -- precedent) — never a day state
    ('trend', 0, 'top',    0),
    ('trend', 1, 'bottom', 1),
    ('trend', 2, 'rise',   2),
    ('trend', 3, 'fall',   3),
    ('trend', 4, 'all',    4),
    ('trend', 5, 'unknown', 5),
    -- signal_sub_type: the family config grid (converted 2026-10-11;
    -- SERIES codes 0.. = the curve cell identity — signal_curves;
    -- THRESHOLD codes = (series + 1) * 100 + width ordinal — the
    -- threshold/history rows; join series = code < 100 ? code :
    -- code // 100 - 1 (label_dim is UNIQUE(domain, label), so the
    -- SINGLE-WIDTH retest kinds use their series code for BOTH
    -- roles — one label, one code)
    ('signal_sub_type', 0, 'rsi3', 0),
    ('signal_sub_type', 1, 'rsi6', 1),
    ('signal_sub_type', 2, 'rsi10', 2),
    ('signal_sub_type', 3, 'rsi14', 3),
    ('signal_sub_type', 4, 'rsi20', 4),
    ('signal_sub_type', 5, 'rsi60', 5),
    ('signal_sub_type', 6, 'boll5', 6),
    ('signal_sub_type', 7, 'boll20', 7),
    ('signal_sub_type', 8, 'boll60', 8),
    ('signal_sub_type', 9, 'ma20_cross', 9),
    ('signal_sub_type', 10, 'ma60_cross', 10),
    ('signal_sub_type', 11, 'ma20_retest', 11),
    ('signal_sub_type', 12, 'ma60_retest', 12),
    ('signal_sub_type', 13, 'ma120_deep', 13),
    ('signal_sub_type', 14, 'ma252_deep', 14),
    ('signal_sub_type', 15, 'ma20_ecross', 15),
    ('signal_sub_type', 16, 'ma60_ecross', 16),
    ('signal_sub_type', 17, 'ma20_eretest', 17),
    ('signal_sub_type', 18, 'ma60_eretest', 18),
    ('signal_sub_type', 19, 'ma120_edeep', 19),
    ('signal_sub_type', 20, 'ma252_edeep', 20),
    ('signal_sub_type', 21, 'ma20_gap', 21),
    ('signal_sub_type', 22, 'ma60_gap', 22),
    ('signal_sub_type', 23, 'ma120_gap', 23),
    ('signal_sub_type', 24, 'ma252_gap', 24),
    ('signal_sub_type', 25, 'ma20_egap', 25),
    ('signal_sub_type', 26, 'ma60_egap', 26),
    ('signal_sub_type', 27, 'ma120_egap', 27),
    ('signal_sub_type', 28, 'ma252_egap', 28),
    ('signal_sub_type', 100, 'rsi3_1pct', 100),
    ('signal_sub_type', 101, 'rsi3_2pct', 101),
    ('signal_sub_type', 102, 'rsi3_3pct', 102),
    ('signal_sub_type', 200, 'rsi6_1pct', 200),
    ('signal_sub_type', 201, 'rsi6_2pct', 201),
    ('signal_sub_type', 202, 'rsi6_3pct', 202),
    ('signal_sub_type', 204, 'rsi6_5pct', 204),
    ('signal_sub_type', 209, 'rsi6_10pct', 209),
    ('signal_sub_type', 300, 'rsi10_1pct', 300),
    ('signal_sub_type', 301, 'rsi10_2pct', 301),
    ('signal_sub_type', 302, 'rsi10_3pct', 302),
    ('signal_sub_type', 304, 'rsi10_5pct', 304),
    ('signal_sub_type', 309, 'rsi10_10pct', 309),
    -- the Wilder failure-swing pattern subs (2026-11-19, the RSI canon
    -- study's graduate): just past the tail-ordinal decade, within the
    -- window's century block
    ('signal_sub_type', 310, 'rsi10_fswing', 310),
    ('signal_sub_type', 400, 'rsi14_1pct', 400),
    ('signal_sub_type', 401, 'rsi14_2pct', 401),
    ('signal_sub_type', 402, 'rsi14_3pct', 402),
    ('signal_sub_type', 404, 'rsi14_5pct', 404),
    ('signal_sub_type', 409, 'rsi14_10pct', 409),
    ('signal_sub_type', 410, 'rsi14_fswing', 410),
    ('signal_sub_type', 500, 'rsi20_1pct', 500),
    ('signal_sub_type', 501, 'rsi20_2pct', 501),
    ('signal_sub_type', 502, 'rsi20_3pct', 502),
    ('signal_sub_type', 600, 'rsi60_1pct', 600),
    ('signal_sub_type', 601, 'rsi60_2pct', 601),
    ('signal_sub_type', 602, 'rsi60_3pct', 602),
    ('signal_sub_type', 700, 'boll5_2std', 700),
    ('signal_sub_type', 701, 'boll5_2p5std', 701),
    ('signal_sub_type', 702, 'boll5_3std', 702),
    ('signal_sub_type', 800, 'boll20_2std', 800),
    ('signal_sub_type', 801, 'boll20_2p5std', 801),
    ('signal_sub_type', 802, 'boll20_3std', 802),
    ('signal_sub_type', 900, 'boll60_2std', 900),
    ('signal_sub_type', 901, 'boll60_2p5std', 901),
    ('signal_sub_type', 902, 'boll60_3std', 902),
    ('signal_sub_type', 1000, 'ma20_s11', 1000),
    ('signal_sub_type', 1001, 'ma20_s21', 1001),
    ('signal_sub_type', 1002, 'ma20_s42', 1002),
    ('signal_sub_type', 1100, 'ma60_s11', 1100),
    ('signal_sub_type', 1101, 'ma60_s21', 1101),
    ('signal_sub_type', 1102, 'ma60_s42', 1102),
    ('signal_sub_type', 1400, 'ma120_d8pct', 1400),
    ('signal_sub_type', 1401, 'ma120_d12pct', 1401),
    ('signal_sub_type', 1500, 'ma252_d8pct', 1500),
    ('signal_sub_type', 1501, 'ma252_d12pct', 1501),
    ('signal_sub_type', 1600, 'ma20_es11', 1600),
    ('signal_sub_type', 1601, 'ma20_es21', 1601),
    ('signal_sub_type', 1602, 'ma20_es42', 1602),
    ('signal_sub_type', 1700, 'ma60_es11', 1700),
    ('signal_sub_type', 1701, 'ma60_es21', 1701),
    ('signal_sub_type', 1702, 'ma60_es42', 1702),
    ('signal_sub_type', 3000, 'ma20_x1pct', 3000),
    ('signal_sub_type', 3001, 'ma20_x2pct', 3001),
    ('signal_sub_type', 3002, 'ma20_x3pct', 3002),
    ('signal_sub_type', 3100, 'ma60_x1pct', 3100),
    ('signal_sub_type', 3101, 'ma60_x2pct', 3101),
    ('signal_sub_type', 3102, 'ma60_x3pct', 3102),
    ('signal_sub_type', 3200, 'ma20_ex1pct', 3200),
    ('signal_sub_type', 3201, 'ma20_ex2pct', 3201),
    ('signal_sub_type', 3202, 'ma20_ex3pct', 3202),
    ('signal_sub_type', 3300, 'ma60_ex1pct', 3300),
    ('signal_sub_type', 3301, 'ma60_ex2pct', 3301),
    ('signal_sub_type', 3302, 'ma60_ex3pct', 3302),
    ('signal_sub_type', 2000, 'ma120_ed8pct', 2000),
    ('signal_sub_type', 2001, 'ma120_ed12pct', 2001),
    ('signal_sub_type', 2100, 'ma252_ed8pct', 2100),
    ('signal_sub_type', 2101, 'ma252_ed12pct', 2101),
    ('signal_sub_type', 2200, 'ma20_g3pct', 2200),
    ('signal_sub_type', 2201, 'ma20_g5pct', 2201),
    ('signal_sub_type', 2202, 'ma20_g8pct', 2202),
    ('signal_sub_type', 2300, 'ma60_g3pct', 2300),
    ('signal_sub_type', 2301, 'ma60_g5pct', 2301),
    ('signal_sub_type', 2302, 'ma60_g8pct', 2302),
    ('signal_sub_type', 2400, 'ma120_g3pct', 2400),
    ('signal_sub_type', 2401, 'ma120_g5pct', 2401),
    ('signal_sub_type', 2402, 'ma120_g8pct', 2402),
    ('signal_sub_type', 2500, 'ma252_g3pct', 2500),
    ('signal_sub_type', 2501, 'ma252_g5pct', 2501),
    ('signal_sub_type', 2502, 'ma252_g8pct', 2502),
    ('signal_sub_type', 2600, 'ma20_eg3pct', 2600),
    ('signal_sub_type', 2601, 'ma20_eg5pct', 2601),
    ('signal_sub_type', 2602, 'ma20_eg8pct', 2602),
    ('signal_sub_type', 2700, 'ma60_eg3pct', 2700),
    ('signal_sub_type', 2701, 'ma60_eg5pct', 2701),
    ('signal_sub_type', 2702, 'ma60_eg8pct', 2702),
    ('signal_sub_type', 2800, 'ma120_eg3pct', 2800),
    ('signal_sub_type', 2801, 'ma120_eg5pct', 2801),
    ('signal_sub_type', 2802, 'ma120_eg8pct', 2802),
    ('signal_sub_type', 2900, 'ma252_eg3pct', 2900),
    ('signal_sub_type', 2901, 'ma252_eg5pct', 2901),
    ('signal_sub_type', 2902, 'ma252_eg8pct', 2902),
    -- ow_* / ovix_* (2026-10-12..19) RETIRED 2026-12-09 with the
    -- options signal families (user-directed): series codes 40-43 and
    -- threshold codes 4100-4307 / 4400 stay reserved (the RECLAIMED
    -- type codes 3/4 use the NEW blocks 6700+ / 6800+ below)
    -- momentum (2026-10-15): the log-return momentum family — SERIES
    -- 50..54 the five lookback axes (mom5/mom20 the FIXED 5/20d
    -- anchors, momshort/mommid/momlong the VOL-ADAPTIVE lookbacks of
    -- analysis.mov_ave_momentum), THRESHOLD codes (series + 1) * 100 +
    -- tail ordinal at 5100..5502 — the nested 1/2/3% tail carve of
    -- the axis's own trailing-10y log-return quantile. Value space =
    -- ln(1 + momentum) (log-return); bars per-code adaptive
    -- percentile quantiles (self-adaptive threshold levels)
    ('signal_sub_type', 50, 'mom5', 50),
    ('signal_sub_type', 51, 'mom20', 51),
    ('signal_sub_type', 52, 'momshort', 52),
    ('signal_sub_type', 53, 'mommid', 53),
    ('signal_sub_type', 54, 'momlong', 54),
    ('signal_sub_type', 5100, 'mom5_1pct', 5100),
    ('signal_sub_type', 5101, 'mom5_2pct', 5101),
    ('signal_sub_type', 5102, 'mom5_3pct', 5102),
    ('signal_sub_type', 5200, 'mom20_1pct', 5200),
    ('signal_sub_type', 5201, 'mom20_2pct', 5201),
    ('signal_sub_type', 5202, 'mom20_3pct', 5202),
    ('signal_sub_type', 5300, 'momshort_1pct', 5300),
    ('signal_sub_type', 5301, 'momshort_2pct', 5301),
    ('signal_sub_type', 5302, 'momshort_3pct', 5302),
    ('signal_sub_type', 5400, 'mommid_1pct', 5400),
    ('signal_sub_type', 5401, 'mommid_2pct', 5401),
    ('signal_sub_type', 5402, 'mommid_3pct', 5402),
    ('signal_sub_type', 5500, 'momlong_1pct', 5500),
    ('signal_sub_type', 5501, 'momlong_2pct', 5501),
    ('signal_sub_type', 5502, 'momlong_3pct', 5502),
    -- rf_break (2026-10-16, THRESHOLD block 5600-5699): the close
    -- beyond the PRIOR day's roof/floor level (the turtle breakout on
    -- the roof_floor_estimates store) per window x method. RETIRED
    -- 2026-10-26 (the legacy cleanup, user-directed): the catch-all
    -- roof-buy / floor-sell decisions 5600-5633 below are decode-only
    -- vocabulary now — the depth/gap studies replaced them with the
    -- deep tiers (5640-5673) and the floor bounce (5680-5683); the
    -- family trades ALL-BUY. Plain labels = the donchian method (the
    -- window's max intraday high / min low, method 1); _med_ = the
    -- median consensus of the five estimate methods per (date,
    -- period) (method 5)
    ('signal_sub_type', 5600, 'rf60_roof', 5600),
    ('signal_sub_type', 5601, 'rf120_roof', 5601),
    ('signal_sub_type', 5602, 'rf252_roof', 5602),
    ('signal_sub_type', 5603, 'rf504_roof', 5603),
    ('signal_sub_type', 5610, 'rf60_floor', 5610),
    ('signal_sub_type', 5611, 'rf120_floor', 5611),
    ('signal_sub_type', 5612, 'rf252_floor', 5612),
    ('signal_sub_type', 5613, 'rf504_floor', 5613),
    ('signal_sub_type', 5620, 'rf60_med_roof', 5620),
    ('signal_sub_type', 5621, 'rf120_med_roof', 5621),
    ('signal_sub_type', 5622, 'rf252_med_roof', 5622),
    ('signal_sub_type', 5623, 'rf504_med_roof', 5623),
    ('signal_sub_type', 5630, 'rf60_med_floor', 5630),
    ('signal_sub_type', 5631, 'rf120_med_floor', 5631),
    ('signal_sub_type', 5632, 'rf252_med_floor', 5632),
    ('signal_sub_type', 5633, 'rf504_med_floor', 5633),
    -- rf_break deep tiers (2026-10-26, the depth-split study's
    -- graduates, temp_scripts/rf_depth_split_study.py): the DEEP
    -- breach legs as their own sub types, BOTH action BUY.
    -- roof_deep = the depth-gated continuation (> the self-adaptive k
    -- bar beyond the prior day's roof; the study's monotone-UP
    -- gradient, ~2x the catch-all's forward blend at k 1-2%).
    -- floor_deep = the capitulation V-bottom (> the k bar below the
    -- prior day's floor; the deeper the breakdown the harder the
    -- forward bounce — the study REVERSED the hypothesized deep-floor
    -- sell). Bars self-adaptive per cell from the config grids
    ('signal_sub_type', 5640, 'rf60_roof_deep', 5640),
    ('signal_sub_type', 5641, 'rf120_roof_deep', 5641),
    ('signal_sub_type', 5642, 'rf252_roof_deep', 5642),
    ('signal_sub_type', 5643, 'rf504_roof_deep', 5643),
    ('signal_sub_type', 5650, 'rf60_floor_deep', 5650),
    ('signal_sub_type', 5651, 'rf120_floor_deep', 5651),
    ('signal_sub_type', 5652, 'rf252_floor_deep', 5652),
    ('signal_sub_type', 5653, 'rf504_floor_deep', 5653),
    ('signal_sub_type', 5660, 'rf60_med_roof_deep', 5660),
    ('signal_sub_type', 5661, 'rf120_med_roof_deep', 5661),
    ('signal_sub_type', 5662, 'rf252_med_roof_deep', 5662),
    ('signal_sub_type', 5663, 'rf504_med_roof_deep', 5663),
    ('signal_sub_type', 5670, 'rf60_med_floor_deep', 5670),
    ('signal_sub_type', 5671, 'rf120_med_floor_deep', 5671),
    ('signal_sub_type', 5672, 'rf252_med_floor_deep', 5672),
    ('signal_sub_type', 5673, 'rf504_med_floor_deep', 5673),
    -- rf_break floor bounce (2026-10-26, the two-method gap study's
    -- graduate, temp_scripts/rf_gap_study.py): the close breaks the
    -- prior day's MEDIAN consensus floor while the DONCHIAN wick
    -- floor still holds below it — the consensus-broken /
    -- wick-intact bounce BUY. Cross-method by construction (ONE
    -- population per window, no method infix); measured t 3.0-4.5 /
    -- hit 57-67% at all four windows. Shipped with the legacy
    -- cleanup that retired the catch-all roof/floor sub types
    -- (5600-5633) — the family is ALL-BUY now
    ('signal_sub_type', 5680, 'rf60_floor_bounce', 5680),
    ('signal_sub_type', 5681, 'rf120_floor_bounce', 5681),
    ('signal_sub_type', 5682, 'rf252_floor_bounce', 5682),
    ('signal_sub_type', 5683, 'rf504_floor_bounce', 5683),
    -- ma_cross breadth additions (2026-10-16, block 5700+): the
    -- market-level breadth rules over the sec_type's own universe —
    -- the Zweig breadth thrust (the 10d EMA of adv/(adv+dec) from
    -- below 0.40 to above 0.615 within 10 sessions, BUY) and the 9:1
    -- up/down days (adv >= 9x dec BUY / dec >= 9x adv SELL, exit
    -- timing); stamped per code (each code's cell measures its own
    -- forward blend of the same market day)
    ('signal_sub_type', 5700, 'ma_breadth_thrust', 5700),
    ('signal_sub_type', 5701, 'ma_9to1_up', 5701),
    ('signal_sub_type', 5702, 'ma_9to1_dn', 5702),
    -- hedge_pairs (2026-10-18, block 5800+): the discoveries of the
    -- long–long anti-correlated pair study, one sub type each —
    -- entry = the broad-market drawdown gate x both legs' σ-depth
    -- (the nested dd{5,10}% x z{1,2} carving, deepest claim first);
    -- harvest = the volatility-harvest staged exits on the pair
    -- ratio z (|z| >= 1.5 / 2 sells the relatively-HIGH leg; the
    -- laggard reaching its OWN leg z >= 1 / 2 sells the second leg);
    -- stops = the beta stop (market >= 20/30% below its 252d high)
    -- and the hedge-regime break (offset corr >= 0 within 60d of a
    -- <= -0.30 reading); regime_flip = the observational hedgeable-
    -- regime turn-on (offset corr <= -0.30 episode first day,
    -- ungated buy).
    -- REWORKED same day (the market-decoupling pass): the market-
    -- drawdown gate made every pair fire the SAME action on the SAME
    -- crash dates (the family traded the broad market, not the pair),
    -- and the same-day MA20 σ leg check was a custom depth gauge.
    -- hp_entry_legs_rsi (5812) replaces the four dd x z entries:
    -- both legs' OWN Short-Term-Movs capitulation signal (Wilder
    -- RSI14 below its per-leg adaptive percentile tail) paired
    -- within ~5 traded days — roughly nearby, never exact-date;
    -- hp_catchup_rsi_hi (5813) replaces the MA20-z catch-up exits:
    -- the laggard's own RSI high-tail breach. The dd entries
    -- (5800-5803), the MA20-z catch-ups (5806/5807) and the beta
    -- stops (5808/5809) are RETIRED (labels stay registered; rows
    -- purged by the next --force run).
    ('signal_sub_type', 5800, 'hp_entry_dd5_z1', 5800),
    ('signal_sub_type', 5801, 'hp_entry_dd5_z2', 5801),
    ('signal_sub_type', 5802, 'hp_entry_dd10_z1', 5802),
    ('signal_sub_type', 5803, 'hp_entry_dd10_z2', 5803),
    ('signal_sub_type', 5804, 'hp_harvest_z15', 5804),
    ('signal_sub_type', 5805, 'hp_harvest_z20', 5805),
    ('signal_sub_type', 5806, 'hp_catchup_z1', 5806),
    ('signal_sub_type', 5807, 'hp_catchup_z2', 5807),
    ('signal_sub_type', 5808, 'hp_stop_mkt_dd20', 5808),
    ('signal_sub_type', 5809, 'hp_stop_mkt_dd30', 5809),
    ('signal_sub_type', 5810, 'hp_stop_regime', 5810),
    ('signal_sub_type', 5811, 'hp_regime_flip', 5811),
    ('signal_sub_type', 5812, 'hp_entry_legs_rsi', 5812),
    ('signal_sub_type', 5813, 'hp_catchup_rsi_hi', 5813),
    -- hp_exit_mkt_high (2026-10-18, the per-code/portfolio vocabulary
    -- split): the market-exhaustion composite SELL — the broad
    -- market's own short-term-movs HIGH-tail signal (RSI above its
    -- adaptive upper tail, ~5d witness) coordinated at the PORTFOLIO
    -- level (response: the pair portfolio) — the highs counterpart of
    -- the entry's market-lows coordination. NOTE the vocabulary
    -- split: the PER-CODE component rules (the market + the leg
    -- industries) are REAL mov_rsi rows (signal_type 0, rsi14_*
    -- sub types, both sides); only the portfolio-level rules carry
    -- the hedge_pairs sub types.
    ('signal_sub_type', 5814, 'hp_exit_mkt_high', 5814),
    -- the 2026-10-19 more-triggers graduates (docs/
    -- hedge_pairs_more_triggers_study_2026-10-19.md): wash = the rf
    -- washout entries (both legs' W-day Donchian-floor breakdown
    -- witnesses alive within 5 pair-days; each window its OWN
    -- population — the rf_break no-carve precedent; the _mkt twin
    -- adds the market's RSI 3pct capitulation witness — the RSI
    -- trio's structural cousin); rho50 = the deep hedgeable turn-on
    -- (offset corr's first day <= -0.50 — the turn-on's one record
    -- since the 2026-10-21 dedup retired the observational shallow
    -- twin hp_regime_flip; the grid measured -0.40 flat / -0.50 the
    -- bar / -0.60 weaker); reclaim60 = the catch-up ENTRY (the weak
    -- leg closing back above its own MA60 — the reclaim mirror of
    -- the catch-up sell; MA20 measured worse on both lenses).
    -- The per-window trio 5815-5817 is RETIRED (the 2026-10-21
    -- dedup — the W window is a run_cells candidate, not an
    -- identity; labels stay registered, rows purged by the next
    -- --force run)
    ('signal_sub_type', 5815, 'hp_entry_wash60', 5815),
    ('signal_sub_type', 5816, 'hp_entry_wash120', 5816),
    ('signal_sub_type', 5817, 'hp_entry_wash252', 5817),
    ('signal_sub_type', 5818, 'hp_entry_wash120_mkt', 5818),
    ('signal_sub_type', 5819, 'hp_entry_rho50', 5819),
    ('signal_sub_type', 5820, 'hp_entry_catchup_reclaim60', 5820),
    -- the 2026-10-20 spread-rotation study's portfolio-first
    -- graduates (docs/hedge_pairs_spread_rotation_study_2026-10-20.md):
    -- the MOMENTUM TILT, the harvest's opposite buy/sell pair.
    -- Divergence (|ratio z| >= k) measured CONTINUATION, not
    -- reversion: the strong leg keeps outperforming (+0.37..+0.55%
    -- fwd) and the toward-strong tilt is the only one that improved
    -- BOTH lenses (dd +0.16..+0.90pp on 62-67% of events); the
    -- proposed mean-reversion direction measured NEGATIVE under every
    -- criterion (per-open -1.24% t=-3.96, no stop rule rescued it).
    -- hp_mom_strong BUYs the strong leg (response px_strong),
    -- hp_mom_lag SELLs the laggard (response px_lag, the exit-timing
    -- bar); the k grid {1.5, 2.0, 2.5} is the run_cells candidate set.
    ('signal_sub_type', 5821, 'hp_mom_strong', 5821),
    ('signal_sub_type', 5822, 'hp_mom_lag', 5822),
    -- hp_harvest (2026-10-21 dedup, user-directed — same-semantics
    -- subs collapse to the one most semantic): the staged harvest
    -- pair hp_harvest_z15/z20 (5804/5805, labels stay registered)
    -- merged into ONE sub — the |ratio z| bar is a run_cells
    -- candidate (bar_def.ratio_z, the per-cell winner picks it), not
    -- an identity; hp_regime_flip (5811) retired — hp_entry_rho50
    -- (5819) is the hedgeable turn-on's one record
    ('signal_sub_type', 5823, 'hp_harvest', 5823),
    -- hp_entry_wash (2026-10-21 dedup): the per-window washout trio
    -- hp_entry_wash60/120/252 (5815-5817, labels stay registered)
    -- merged into ONE sub — the W window is a run_cells candidate
    -- (bar_def.window, the per-cell winner picks it), not an
    -- identity; the recorded value is the fetch's combined washdepth
    -- gauge (the deepest alive witness's window)
    ('signal_sub_type', 5824, 'hp_entry_wash', 5824),
    -- the 2026-10-23 more-triggers graduates II (docs/
    -- portfolio_more_triggers_study_2026-10-23.md): the coordination
    -- WIDENING subs — every member a SOURCED cell on >= 2 codes (the
    -- member-action invariant holds at two), each measured on the
    -- 36-pair universe (all pooled t >= 6.8, year-majority positive,
    -- drawdown troughs better than the wash entries'):
    -- hp_entry_rsi_legs = both legs' RSI capitulation, MARKET-FREE
    -- (the trio's two-leg core without its rarest conjunct; raw
    -- episodes 225 at tail 3, winner-picked ~138); hp_entry_wash_rsi =
    -- ONE leg's Donchian-floor breakdown + the OTHER leg's RSI-3pct
    -- witness (the wash's cross-gauge cousin; winner-picked ~256);
    -- hp_entry_wash_mkt1 = ONE leg's floor breakdown + the market's
    -- RSI-3pct witness (the wash120_mkt trio with one leg;
    -- winner-picked ~361). The tail/window grids ride bar_def (the
    -- run_cells candidate convention); the coordinated SELL side
    -- measured OUT (both legs' RSI exhaustion is sign-aligned
    -- NEGATIVE — tops continue; the equity asymmetry on the pair).
    ('signal_sub_type', 5825, 'hp_entry_rsi_legs', 5825),
    ('signal_sub_type', 5826, 'hp_entry_wash_rsi', 5826),
    ('signal_sub_type', 5827, 'hp_entry_wash_mkt1', 5827),
    -- the fresh typical-solution trio (2026-10-24, user-directed
    -- "most typical negative correlation two curve and one broadmarket,
    -- typical and simple"; the prior sub inventory 5812-5827 stays
    -- registered for old-history decode only): hp_entry_trio = ALL
    -- THREE curves (both offset-opposite legs + the broad market
    -- 000300) in their own RSI capitulation tails the same day — the
    -- co-wash BUY of the inverse-vol long-long pair (3 sourced mov_rsi
    -- member cells, one per curve) — the ONE shipped sub type; the
    -- blow-off mirror is the engine's MEASURED asymmetry check
    -- (measured thin — coordinated tops CONTINUE; rows discarded), so
    -- hp_exit_trio stays the check's registered vocabulary with no
    -- writer. The tail grid rides bar_def (the run_cells candidate
    -- convention; nested deepest-tail-first carving).
    ('signal_sub_type', 5828, 'hp_entry_trio', 5828),
    ('signal_sub_type', 5829, 'hp_exit_trio', 5829),
    -- the SIMPLIFIED portfolio's witness vocabulary (2026-10-24):
    -- the triggered portfolio signal sets its own cell-level member
    -- records (one per curve, at each curve's own day); no rule rows
    -- carry the label — payload vocabulary only. 2026-10-25 (user-
    -- directed "diff legs or roles should have diff sub types"): the
    -- per-ROLE witness labels supersede 5830 for new rows (each
    -- curve's role is its own sub type — market / leg A / leg B);
    -- 5830 stays registered for old-history decode only
    ('signal_sub_type', 5830, 'hp_rsi_witness', 5830),
    ('signal_sub_type', 5831, 'hp_rsi_witness_mkt', 5831),
    ('signal_sub_type', 5832, 'hp_rsi_witness_leg_a', 5832),
    ('signal_sub_type', 5833, 'hp_rsi_witness_leg_b', 5833),
    -- the SPREAD one-buy-one-sell sub (2026-10-25, user-directed "one
    -- buy one sell by the spread between two negative corr curves,
    -- disregarding the benchmark curve"; study temp_scripts/
    -- spread_pair_study.py): hp_entry_spread = the pair's long-short
    -- SPREAD curve (w_a*r_a - w_b*r_b compounded over the fetch's own
    -- lagged inverse-vol weights, NO market curve) in its own Wilder-
    -- RSI(14/10) bottom tail vs its own adaptive percentile bar — the
    -- classic pairs CONVERGENCE trade: BUY the laggard leg A, SELL the
    -- leader leg B (response = the spread value's forward blend).
    -- Measured: the RAW population is negative (pooled -0.08..-0.17%
    -- every window x tail — the 2026-10-20 ratio-z negative
    -- reproduces on the RSI axis); the edge lives in the per-pair
    -- winners (25/48 pairs, pooled +0.55% t=4.70 hit 61% 5/6 yrs).
    -- hp_exit_spread = the top-tail convergence MIRROR — the engine's
    -- measured asymmetry check, rows discarded (no writer); the
    -- per-ROLE witness labels hp_spread_buy_leg / hp_spread_sell_leg
    -- are payload vocabulary only (the bought laggard leg A and the
    -- sold leader leg B at the event day)
    ('signal_sub_type', 5834, 'hp_entry_spread', 5834),
    ('signal_sub_type', 5835, 'hp_spread_buy_leg', 5835),
    ('signal_sub_type', 5836, 'hp_spread_sell_leg', 5836),
    ('signal_sub_type', 5837, 'hp_exit_spread', 5837),
    -- hp_debt_wash (2026-11-29, the hedge_pairs DEBT mode — user-directed
    -- "in Hedge Pairs signals, set up a new mode debt"; the rule became
    -- the pair's TWO legs the same day, user-directed "refactor the rule
    -- that there should be two legs" + "restudy for bond yield what
    -- proper tech trend to use rather than rsi10 which is for stock"):
    -- the BUY — a broad-market index in its own RSI capitulation tail
    -- while its ChinaBond yield leg is RALLYING (the yield at or below
    -- kσ under its trailing 20-row mean — the bond-native trend gauge
    -- that replaced the stock RSI on the price image); the index is
    -- bought with the yield leg as the hedge (response = the index
    -- leg's forward blend). Measured (temp_scripts/
    -- hp_debt_leg_trend_study_2026-11-29.py): +1.52% blend20 while the
    -- yield leg rallies at 2σ vs the single-leg wash's +0.14%, −1.34%
    -- while it sells off
    -- SINCE 2026-11-30 (user-directed "2026-10-16 should have no
    -- signal … if approach to all year low, should consider sell … on
    -- low yield consider sell, high yield consider buy") the wash fires
    -- only under the LEVEL VETO (the yield more than 10 → 5bp above its
    -- trailing-year low — the bond not at its all-year high) and the
    -- SEE-SAW ON (the 120-row corr of the index's return with the
    -- yield's change > 0); the rally became rungs 2/1.5/1σ with NONE
    -- the loosest at-least rung
    ('signal_sub_type', 5838, 'hp_debt_wash', 5838),
    -- hp_debt_witness_yield: the yield leg's WITNESS record on a debt
    -- wash event (payload vocabulary only, no rule rows behind it) —
    -- the leg's yield-level z against its trailing 20-row mean vs the
    -- event's rally rung (at or below the bar on a rally rung; context
    -- on the none rung) + the two regime readings (its bp above the
    -- trailing-year low, the pair's see-saw corr)
    ('signal_sub_type', 5839, 'hp_debt_witness_yield', 5839),
    -- hp_debt_yield_high (2026-11-30, "high yield → buy"): the DEBT
    -- mode's BUY-the-bond rule — the yield leg turns back BELOW its
    -- trailing-year (252-row) 95th-percentile band high after ≥ 5 rows
    -- above it (the bond at its all-year LOW price turning up); the
    -- response is the bond leg's own forward blend (unselected: the
    -- turn +0.204% blend20 / hit 88% vs the break day's −0.08%)
    ('signal_sub_type', 5840, 'hp_debt_yield_high', 5840),
    -- hp_debt_witness_level: the yield leg's WITNESS record on a
    -- hp_debt_yield_high event (payload vocabulary only) — the LEVEL
    -- turn: the yield back below its year-high band after the HIGH
    -- streak (the leg BOUGHT)
    ('signal_sub_type', 5841, 'hp_debt_witness_level', 5841),
    -- hp_debt_blowoff (2026-12-02, user-directed "try both direction
    -- that for now only anchor debt curve sell only, also add buy as
    -- well, also do opposite for index curve"): the DEBT mode's
    -- blow-off MIRROR of the wash — SELL the index at its RSI blow-off
    -- TOP tail within the ANCHOR WINDOW of a yield-SPIKE signal class
    -- (a selloff rung — the yield at or above +zσ over its trailing
    -- 20-row mean — or the recently-LOW level-RSI entry, NONE the
    -- loosest at-least rung), under the MIRRORED LEVEL VETO (the yield
    -- more than 10 → 5bp BELOW its trailing-year high — the yield
    -- pressing its year high is the turn rule's territory) and the
    -- same SEE-SAW ON; the bond leg's stance by the SAME recent-high
    -- determination (BOUGHT at the selloff events — the axiom's
    -- cheap-bond side, "add buy as well"); the response the index
    -- leg's own forward blend
    ('signal_sub_type', 5842, 'hp_debt_blowoff', 5842),
    -- signal_type 9 (2026-10-26, user-directed): the REBOUND family —
    -- the drop→rebound→resolution episodes of the ma-spread rebound
    -- study (temp_scripts/ma_spread_rebound_study.py +
    -- docs/ma_spread_rebound_study_2026-10-26.md): a big drop from the
    -- trailing-Wd high (>= the depth bar), the running trough, the
    -- rebound peak, and the causal RESOLUTION (trough-break /
    -- rollover / high-reclaim). The PE-conditioned variant half (the
    -- is_pe_boosted PK axis) was unlinked 2026-11-01 — the plain
    -- population only.
    ('signal_type', 9, 'rebound', 9),
    -- the rebound family's sub types (block 5900+): {kind}_{window} —
    -- capit = the CAPITULATION trough-break (further-drop resolution;
    -- the study's strongest fwd20 population after big drops, PE
    -- barbell: cheap strongest, rich delayed, middle dead);
    -- fail = the FAILED RECLAIM (rollover with the recovery ratio in
    -- [0.90, 1.0) — the stall just below the last high, the
    -- further-drop population, exit timing; works only outside cheap
    -- PE); reclaim = the FULL RECLAIM (close above the prior high —
    -- the next rebound measures the strongest, H2's graduate).
    ('signal_sub_type', 5900, 'rebound_capit_60', 5900),
    ('signal_sub_type', 5901, 'rebound_capit_252', 5901),
    ('signal_sub_type', 5902, 'rebound_fail_60', 5902),
    ('signal_sub_type', 5903, 'rebound_fail_252', 5903),
    ('signal_sub_type', 5904, 'rebound_reclaim_60', 5904),
    ('signal_sub_type', 5905, 'rebound_reclaim_252', 5905),
    -- signal_type 10 (2026-10-26): the MACD family — the typical-EMA
    -- study's product (the most typical EMA usage is the classic MACD
    -- set 12/26/9; the tech_stats tables carry ema12/ema26 since the
    -- same day, replacing the nearby non-standard span 10). The
    -- classic signal-line crossover: MACD line = ema12 - ema26
    -- (computed in the family's fetch from the base closes), signal
    -- line = its own EMA9.
    ('signal_type', 10, 'macd', 10),
    -- the macd family's sub types (block 6000+): the classic
    -- signal-line crossover — macd_cross_up = the bullish crossover
    -- BUY (the momentum turn), macd_cross_dn = the bearish crossover
    -- SELL (exit timing — the equity asymmetry)
    ('signal_sub_type', 6000, 'macd_cross_up', 6000),
    ('signal_sub_type', 6001, 'macd_cross_dn', 6001),
    -- signal_type 11 (2026-11-16): the crowdedness family — the market
    -- crowdedness composite (the nightly pool-level crowding gauge over
    -- each index's member-stock pool) as rule cells on the INDEX
    -- itself; the crowdedness stats are the assistant metric, the
    -- trade is the index. v3 the same day (user-directed "no long
    -- period percentiles, but should consider recent crowdedness and
    -- underlying curve ups and downs" — the v2 trailing-10y
    -- quantile-tail triggers measured out; studies
    -- temp_scripts/crowd_action_study{,2,3}.py): the trigger is the
    -- crowd's RECENT-EXTREME state (60-row window) gated by the
    -- underlying index's own 10d direction.
    ('signal_type', 11, 'crowdedness', 11),
    -- the crowdedness family's sub types (block 6120+, the v3
    -- recent-extreme inventory; the v2 long-percentile tail block
    -- 6100-6111 was retired the same day — its rows purged with the
    -- v3 --force rebuild): {hot set}_{axis}_{state} over the TWO
    -- HOT-SET BASES x the two score axes x the two states.
    -- roll_* = the DAILY-ROLLING hot set (re-ranked every date —
    -- analysis.market_crowdedness); year_* = the THIS-YEAR pinned hot
    -- set (the date's own calendar year's frozen roster —
    -- analysis.market_crowdedness_year joined on hot_year = the
    -- date's year, chained across years). Within each base _score_* =
    -- the RAW composite (the 0.30/0.30/0.25/0.15 blend of the four
    -- pillar percentiles), _ma5_* its 5-pool-date moving average (the
    -- ONLINE read).
    --   drain  BUY   the crowd at its trailing 60-row LOW while the
    --               index ROSE over its own trailing 10 rows (+0.39 /
    --               +0.52 / +0.62 / +0.63% forward blend on the four
    --               bases) — the crowd drained while price rose: the
    --               move is not overcrowded;
    --   pilein SELL  the crowd at its trailing 60-row HIGH while the
    --               index FELL over its own trailing 10 rows (-0.60%
    --               on the raw score base) — distribution churn in a
    --               decline, exit timing. The hot-tech confirmation
    --               gate measured formulation-dependent (it helped the
    --               20-row pile-in but flipped the 60-row one) — not
    --               shipped (the honest negative stands).
    ('signal_sub_type', 6120, 'crowd_roll_score_drain', 6120),
    ('signal_sub_type', 6121, 'crowd_roll_score_pilein', 6121),
    ('signal_sub_type', 6122, 'crowd_roll_ma5_drain', 6122),
    ('signal_sub_type', 6123, 'crowd_roll_ma5_pilein', 6123),
    ('signal_sub_type', 6124, 'crowd_year_score_drain', 6124),
    ('signal_sub_type', 6125, 'crowd_year_score_pilein', 6125),
    ('signal_sub_type', 6126, 'crowd_year_ma5_drain', 6126),
    ('signal_sub_type', 6127, 'crowd_year_ma5_pilein', 6127),
    -- the v4 additions (2026-11-16, user-directed: 2020-05-29 /
    -- 2022-10-26 / 2025-06-03 / 2026-10-30 must fire BUYs and
    -- 2024-11-11 / 2026-06-24 SELLS — the v3 states missed each for a
    -- different reason; studies temp_scripts/crowd_action_study4..7 +
    -- crowd_date_diagnosis):
    --   drain_floor  BUY  the crowd composite at its trailing-250-row
    --               bottom (pos <= 0.10) while the index ticks up
    --               (ret5 > 0) — the year-scale crowd floor with the
    --               first up-tick (the 2020-05-29 / 2025-06-03
    --               signature; family-scoped LOOSE gate: only a
    --               negative measured mean is rejected)
    --   tech_washout BUY  the hot set's median px-vs-MA60 percentile
    --               under water (<= 0.10 at a fresh 20-row depth low
    --               with volume picking up, or <= 0.20 at an
    --               amount-climax >= 0.80) — the falling-knife
    --               capitulation catch, any direction (+0.92% forward
    --               blend pooled; the 2022-10-26 / 2026-10-30
    --               signature)
    --   tech_euphoria SELL the crowd ma5 at its 60-row high or within
    --               10% of its trailing-year high while the hot set's
    --               px-vs-MA20 percentile >= 0.85 — the blow-off
    --               stretch (the 2026-06-24 signature; sells are not
    --               pooled-gated — the per-cell gate judges)
    --   tech_euphoria_div SELL the euphoria stretch with the crowd
    --               composite ALREADY turning down (score_chg5 < 0) —
    --               the price/crowd divergence (-0.70% raw forward on
    --               000001; the 2024-11-11 signature)
    ('signal_sub_type', 6128, 'crowd_roll_score_drain_floor', 6128),
    ('signal_sub_type', 6129, 'crowd_year_score_drain_floor', 6129),
    ('signal_sub_type', 6130, 'crowd_tech_washout', 6130),
    ('signal_sub_type', 6131, 'crowd_tech_euphoria', 6131),
    ('signal_sub_type', 6132, 'crowd_tech_euphoria_div', 6132),
    -- signal_type 12 (2026-11-18): the volatility family — the
    -- realized-volatility panel (analysis.volatility, the daily
    -- per-security vol build) as rule cells: the LEVERAGE-EFFECT
    -- tails (realized-vol peaks cluster at price troughs — "local
    -- top volatility signals local low price"). spike BUY = a vol
    -- axis above its own trailing top-q adaptive tail with price
    -- below its 5-rows-ago close (the fear leg); crush SELL = below
    -- its bottom tail with price within 2% of its trailing-60-row
    -- high (complacency at the top, exit timing). Data-driven
    -- universe (the codes with vol rows — index only while the
    -- panel's run scope is the study indices).
    ('signal_type', 12, 'volatility', 12),
    -- the volatility family's sub types: the FIRST grid (block 6200+,
    -- the all-history 2520d top-{1,2,3}% tails) is RETIRED the same
    -- day it shipped (2026-11-18, user-directed "too few signals — a
    -- rough check on 000001 volatility should have 2 dozens local
    -- volatility spikes": the whole-history tails are degenerate on
    -- the panel's ~7y history, only the 2024-10 mega-cluster ever
    -- breaching them — 000001 fired 4 events; the labels stay
    -- decode-only for the purged first build's performance snapshots)
    ('signal_sub_type', 6200, 'hv20_1pct', 6200),
    ('signal_sub_type', 6201, 'hv20_2pct', 6201),
    ('signal_sub_type', 6202, 'hv20_3pct', 6202),
    ('signal_sub_type', 6203, 'ewma_1pct', 6203),
    ('signal_sub_type', 6204, 'ewma_2pct', 6204),
    ('signal_sub_type', 6205, 'ewma_3pct', 6205),
    -- the volatility family's LOCAL-tail sub types (block 6210+):
    -- the (axis × nested tail pct) grid over the trailing-252d
    -- adaptive quantiles (the panel's own pct_rank_252 convention),
    -- both actions per sub type — hv20 = the 20-row close-to-close
    -- realized vol, ewma = the RiskMetrics fast vol (λ=0.94); the
    -- tail pct is the deepest claiming tail (5 ⊃ 10 ⊃ 15 ⊃ 20)
    ('signal_sub_type', 6210, 'hv20_5pct', 6210),
    ('signal_sub_type', 6211, 'hv20_10pct', 6211),
    ('signal_sub_type', 6212, 'hv20_15pct', 6212),
    ('signal_sub_type', 6213, 'hv20_20pct', 6213),
    ('signal_sub_type', 6214, 'ewma_5pct', 6214),
    ('signal_sub_type', 6215, 'ewma_10pct', 6215),
    ('signal_sub_type', 6216, 'ewma_15pct', 6216),
    ('signal_sub_type', 6217, 'ewma_20pct', 6217),
    -- signal_type 13 + the nw_* block 6220-6235 RETIRED 2026-11-22:
    -- the news_wash family was deleted (its rows and labels); the
    -- codes stay reserved. (Its vocabulary briefly fed the removed
    -- signal-amplification tier's news anatomy — that tier was
    -- removed 2026-12-09, user-directed.)
    -- signal_type 14 (2026-12-03): debt_rf — the ChinaBond yield-curve
    -- Roof/Floor Trendlines signal family (strategy singleton + next-day
    -- forecast on sec_type=4 'debt'; strictly causal off
    -- analysis.debt_roof_floor_lines + estimates; house debt axiom:
    -- yield high = BUY, yield low = SELL). Sub-types (block 6300+):
    --   6300 debt_rf_reject           60d OLS channel roof rejection / floor bounce
    --   6301 debt_rf_touch            60d OLS channel roof (>=85%) / floor (<=15%) entry
    --   6302 debt_rf_trendline_reject 120d anchor trendline rejection / bounce
    ('signal_type', 14, 'debt_rf', 14),
    ('signal_sub_type', 6300, 'debt_rf_reject', 6300),
    ('signal_sub_type', 6301, 'debt_rf_touch', 6301),
    ('signal_sub_type', 6302, 'debt_rf_trendline_reject', 6302),
    -- signal_type 15-18 (2026-12-07): the MONEY-FLOW families — the four
    -- volume-weighted indicators the ma-spread pipeline materializes in
    -- analysis.mov_ave_money_flow (its money_flow internal step). Each
    -- indicator is its OWN signal type so the Short-Term Movs pick strip
    -- can disable the ones a security's source cannot compute (no
    -- turnover -> all four; close + turnover only, no published
    -- high/low -> cmf and ad, whose whole content is the close's
    -- position inside the day's range): vwap = the Volume-Weighted
    -- Average Price (rolling 20/60-day + month-anchored, built from
    -- typical price and turnover), mfi = the Money Flow Index (the
    -- volume-weighted RSI), cmf = the Chaikin Money Flow, ad = the
    -- Accumulation/Distribution line. Value source and input
    -- availability: analysis.mov_ave_money_flow (input_mode).
    ('signal_type', 15, 'vwap', 15),
    ('signal_type', 16, 'mfi', 16),
    ('signal_type', 17, 'cmf', 17),
    ('signal_type', 18, 'ad', 18),
    -- the MONEY-FLOW families' sub types (block 6400+), one block per
    -- family. Both actions per sub type unless named: vwap20_cross /
    -- vwapmo_cross = the close crossing the rolling 20-day / the
    -- month-anchored VWAP; vwap20_stretch = the close k sigma-band
    -- beyond the rolling VWAP; vwap20_bounce (BUY) = a pullback that
    -- tags a rising VWAP and closes back above it; vwap20_reject (SELL)
    -- = the mirror rally into a falling VWAP that stalls. mfi{W}_{p}pct
    -- = the Money Flow Index below/above its own trailing per-code
    -- quantile tail (W in {14, 10}); mfi{W}_fswing (BUY) = the Wilder
    -- failure swing on the MFI; mfi14_div = the MFI-vs-price
    -- divergence. cmf20_cross = the CMF(20) crossing a +/- buffer
    -- band; cmf20_div = the CMF-vs-price divergence. ad_div = the
    -- A/D-line-vs-price divergence; ad_osc_cross = the Chaikin
    -- oscillator's zero-line cross; ad_mismatch = the A/D trend
    -- against the price trend (accumulation / distribution).
    ('signal_sub_type', 6400, 'vwap20_cross', 6400),
    ('signal_sub_type', 6401, 'vwapmo_cross', 6401),
    ('signal_sub_type', 6402, 'vwap20_stretch', 6402),
    ('signal_sub_type', 6403, 'vwap20_bounce', 6403),
    ('signal_sub_type', 6404, 'vwap20_reject', 6404),
    ('signal_sub_type', 6410, 'mfi14_1pct', 6410),
    ('signal_sub_type', 6411, 'mfi14_2pct', 6411),
    ('signal_sub_type', 6412, 'mfi14_3pct', 6412),
    ('signal_sub_type', 6413, 'mfi14_5pct', 6413),
    ('signal_sub_type', 6414, 'mfi10_1pct', 6414),
    ('signal_sub_type', 6415, 'mfi10_2pct', 6415),
    ('signal_sub_type', 6416, 'mfi10_3pct', 6416),
    ('signal_sub_type', 6417, 'mfi10_5pct', 6417),
    ('signal_sub_type', 6420, 'mfi14_fswing', 6420),
    ('signal_sub_type', 6421, 'mfi10_fswing', 6421),
    ('signal_sub_type', 6422, 'mfi14_div', 6422),
    ('signal_sub_type', 6430, 'cmf20_cross', 6430),
    ('signal_sub_type', 6431, 'cmf20_div', 6431),
    ('signal_sub_type', 6440, 'ad_div', 6440),
    ('signal_sub_type', 6441, 'ad_osc_cross', 6441),
    ('signal_sub_type', 6442, 'ad_mismatch', 6442),
    -- signal_type 19 (2026-12-07): the SEESAW family — the Stock-Bond
    -- See-Saw (股债跷跷板) as standalone rule cells (user-directed
    -- "study Stock-Bond See-Saw ... implement it to analysis signal
    -- short term tech to debt and reversely non-debt as new signal
    -- rules"): the flight-to-quality wash — the index in its own RSI
    -- bottom-tail capitulation (the mov_rsi bar machinery verbatim)
    -- WHILE the code's OWN see-saw gauge is ON (the rolling Pearson
    -- corr of its daily return with the 10Y CGB yield change above the
    -- gauge bar — the analysis.debt_stock_bond_seesaw /
    -- hedge-pairs-DEBT definition; POSITIVE = the see-saw). Measured
    -- (temp_scripts/seesaw_signal_rules_study{,2}_2026-12-07.py, 10
    -- test indices, strict T+1 blends, K=5): the ON gate improves
    -- every wash cell (pooled t 2.2-3.3 at > 0); the stronger gauge
    -- c120 > 0.05 sharpens to t 3.2-3.8; 4/6 years positive (2022 and
    -- 2026 negative — the 2026 leg is the year-low-yield cluster the
    -- hedge_pairs LEVEL VETO exists for; the time-shifted placebo
    -- reads similar — the gate's value is the avoidance + the year
    -- count, stated never dressed). ALL-BUY (the blow-off sell side
    -- measured negative twice in the repo's record — the equity
    -- asymmetry); at-least tail populations (no nested carve — the
    -- hedge-trio precedent for monotone per-tail conditions); index
    -- sec_type only; NOT live-wired. The reverse direction (equity ->
    -- bond) lives in the debt scope of Short-Term Movs
    -- (analysis.debt_seesaw_signal — the SeesawSignalStep).
    ('signal_type', 19, 'seesaw', 19),
    -- sub types (block 6500+): ss{w}_{p}pct = the RSI(w) bottom-p%
    -- wash under the see-saw gate — w in {10, 14} (the measured best
    -- windows), p in {1, 2, 3, 5} (the at-least tail grid).
    ('signal_sub_type', 6500, 'ss10_1pct', 6500),
    ('signal_sub_type', 6501, 'ss10_2pct', 6501),
    ('signal_sub_type', 6502, 'ss10_3pct', 6502),
    ('signal_sub_type', 6503, 'ss10_5pct', 6503),
    ('signal_sub_type', 6504, 'ss14_1pct', 6504),
    ('signal_sub_type', 6505, 'ss14_2pct', 6505),
    ('signal_sub_type', 6506, 'ss14_3pct', 6506),
    ('signal_sub_type', 6507, 'ss14_5pct', 6507),
    -- signal_type 20 custom (2026-12-10 as 'simple'; renamed 'custom' 2026-12-12, user-directed): the CUSTOM rules tier — a
    -- lightweight signal family with its OWN table pair
    -- (analysis_signals.custom_rules + custom_signals, modelled on the
    -- signal tier's signal_rules + history_signals), fired AS DEFINED
    -- (no trend/regime cells, no measured gate/pooled verdict — the
    -- evidence is informational). NOT in the SIGNAL_FAMILY_ENTRIES
    -- registry: its own module analysis.analysis_signals.custom (the
    -- valuation/risks tier shape), its own page
    -- /analysis/signals/custom. First rule: open_close_gap; second
    -- rule ema6_slope_gap (2026-12-11 as ma5_slope_gap; renamed +
    -- rebased to the precomputed tech_stats EMA6 2026-12-12); third
    -- rule ema6_slope_deacceleration (2026-12-12 as the SELL-ONLY
    -- ema6_slope_drop; renamed + given the BUY mirror the same day —
    -- the turn sub rule ema6_slope_turn 6602 REMOVED 2026-12-12,
    -- user-directed).
    ('signal_type', 20, 'custom', 20),
    -- sub types (block 6600+): open_close_gap = the open-close-gap
    -- rule v3 (2026-12-10) — the day's GAP = its move in σ units on
    -- EITHER gauge (open-to-close |close-open| or close-to-close
    -- |close-prev|, each vs its own trailing 255-row std, shifted 1);
    -- the day's gap READING is the larger. BUY on a quiet day (gap <
    -- 0.6σ, both gauges) closing a ≥5-traded-day stretch with ≥60%
    -- down-gap days (a DOWN move > 0.6σ on either gauge) containing a
    -- displacement (≥1 day >1.25σ or ≥2 days >1σ, either gauge,
    -- direction-neutral); the cutoff = that most recent stretch's
    -- first day; SELL the exact mirror on up-gap days (exit timing).
    ('signal_sub_type', 6600, 'open_close_gap', 6600),
    -- 6601 ema6_slope_gap (2026-12-11 as ma5_slope_gap; EMA6 + rename
    -- 2026-12-12, user-directed "update to EMA6, and correct naming as
    -- well to EMA6, and there is existing EMA6 in analysis so do not
    -- duplicate calculation"): the custom tier's second rule — the
    -- narrow-gap fade of a consistent EMA6 trend stretch. The PREV
    -- stretch (>= 5 consecutive traded days, ending the day BEFORE the
    -- trigger) of CONSISTENT EMA6 slope sign (EMA6 = the PRECOMPUTED
    -- stats.*_tech_stats.ema6 — span 6, the recursive EMA whose recent
    -- days carry exponentially heavier weight, read never recomputed,
    -- the macd family's value-source precedent; was an SMA5 at the
    -- rule's first build, an in-engine EMA5 for one day);
    -- slope = EMA6 vs its prior-row value — every daily slope the same
    -- sign); the trigger day's gap reading (the SAME shared gauge the
    -- open_close_gap rule reads — the larger of open-to-close and
    -- close-to-close, each vs its own trailing 255-row std, shifted 1)
    -- is NARROW: < 0.4σ, both gauges quiet. slope > 0 (a rising-EMA6
    -- stretch) → SELL (exit timing); slope < 0 (a falling-EMA6 stretch)
    -- → BUY (reversal). One fire per stretch episode (the first
    -- narrow-gap day inside each consecutive qualifying run — the
    -- open_close_gap episode convention); the cutoff = the stretch's
    -- first day.
    ('signal_sub_type', 6601, 'ema6_slope_gap', 6601),
    -- 6603 ema6_slope_deacceleration (2026-12-12 as the SELL-ONLY
    -- 'ema6_slope_drop'; RENAMED + given the BUY MIRROR the same day,
    -- user-directed "rename EMA6 Slope Drop to EMA6 Slope
    -- Deacceleration, then mirror Sell for EMA6 Slope Deacceleration
    -- to implement for Buy as well"; the turn sub rule 6602
    -- 'ema6_slope_turn' REMOVED the same day): the custom tier's
    -- THIRD rule. The SAME shared EMA6 machinery (EMA6 = the
    -- precomputed tech_stats ema6, read never recomputed; slope =
    -- EMA6 vs its prior-row value) with a different TRIGGER. The
    -- slope precondition UPDATED the same day (user-directed "update
    -- in EMA6 Slope Drop, slope at least two days be higher than
    -- average to trigger sells" — the >= 5-day consistent-rising run
    -- became the ABOVE-AVERAGE run, mirrored to the BELOW-AVERAGE
    -- run on the buy side): the PREV stretch = the last >= 2
    -- consecutive traded days whose EMA6 slope sat on ONE side of
    -- its own trailing 255-row average (the mean of the PRIOR
    -- window's slopes, min 60, shifted 1 — the day's own slope never
    -- enters its own average) — all HIGHER (an above-average climb,
    -- the sell side) or all LOWER (a below-average decline, the buy
    -- side), ending the day BEFORE the trigger. The TRIGGER: the
    -- day's gap reading (the SAME shared gauge the open_close_gap
    -- rule reads — the larger of open-to-close and close-to-close,
    -- each vs its own trailing 255-row std, shifted 1) is BIG:
    -- > 1.0σ (EMA6_DEACC_GAP_BAR — the rule fires BEYOND the bar,
    -- unlike the two gap rules' quiet/narrow fires under theirs),
    -- AND the day is a REAL DEACCELERATION of its stretch's side:
    -- the curvature (the slope's own one-row change) turned AGAINST
    -- it beyond a 0.002%-of-close noise floor — NEGATIVE on the
    -- above-average climb (the rollover → SELL, exit timing;
    -- user-directed "do not sell if curve is accelerating, or almost
    -- unchange, i.e., curvature changes signs"), POSITIVE on the
    -- below-average decline (the fall deaccelerating → BUY,
    -- reversal). Every qualifying day fires (fired as defined — a
    -- second big day inside the same above/below-average run fires
    -- again); the cutoff = the above/below-average stretch's first
    -- day; the recorded signal is the trigger day's gap in σ units
    -- vs reference 1.0 (excess POSITIVE — the fires sit beyond the
    -- bar).
    ('signal_sub_type', 6603, 'ema6_slope_deacceleration', 6603),
    -- 6604 no_jump (2026-12-13, user-directed "in analysis custom signal,
    -- add a new family no jump, that is no action of sell nor buy if close
    -- to close has a large gap; study stats by 2 year audit what std
    -- should be to set up as threshold, proof by recent future extremes
    -- are coming near"): the custom tier's FOURTH rule and its first
    -- NO-ACTION rule. The day's CLOSE-TO-CLOSE gap |close - prev close|
    -- vs its own trailing 2y std (510 rows, min 60, shifted 1) — the
    -- CLOSE gauge alone — reads BEYOND 4.5σ: the bar the 2-year audit
    -- (2024-12-11..2026-12-11 over the three nightly scopes) set as the
    -- SMALLEST one whose jump days stay within 3% of the days in every
    -- scope AND whose next jump day comes within 5 traded rows at least
    -- 2x as often as on the other days (33..47% vs 6..9%, every year
    -- 2020..2026). Every jump day fires BOTH sides at a fixed NEGATIVE
    -- confidence (-150bp): NO BUY and NO SELL — advice against the
    -- action, never the inverse action; direction-neutral.
    ('signal_sub_type', 6604, 'no_jump', 6604),
    -- no-action 6605..6609 (2026-12-13, user-directed "about no jump in
    -- custom analysis signals, study and add history 5d or more day ema
    -- and ohlc and close to close gap as prior knowledge to make no
    -- action decision, such as already observed large rise/falls in
    -- earlier days, also study to improve the no action rules to
    -- increase more actions; also study only what usually no action
    -- rules should be, then implement as sub signal rules in custom
    -- signals"): the custom tier's ONE-SIDED no-action rules. The
    -- prior knowledge on a jump day (6604's bar) — the earlier days'
    -- EMA6 move over the prior 5 rows, the day's turnover vs its own
    -- prior-252-row mean, the ETF breadth (the share of the universe
    -- jumping the same way) — decides the side: each rule fires its
    -- ONE declined side at the fixed NEGATIVE confidence (-150bp)
    -- where that action measured a loss on >= 5 of six lenses (row
    -- mean / row hit / date-equal mean / the <= 2022 and >= 2023
    -- halves / >= 2/3 of the years) and leaves the other side free;
    -- no_jump keeps the direction-neutral remainder. 6605
    -- no_capitulation_sell: NO SELL on the DOWN jump that reverts (an
    -- index down jump on light turnover < 1.6x or after an observed
    -- large fall, EMA6 <= -4% over the prior 5 rows; a stock down jump
    -- after such a fall; an ETF down jump the market joined, or a lone
    -- one without a large rise). 6606 no_breakout_sell: NO SELL on the
    -- UP jump that continues (an index up jump under the 3x
    -- volume-climax bar; any stock up jump; an ETF up jump the market
    -- joined that does not land on an observed large rise). 6607
    -- no_climax_buy: NO BUY on an index UP jump on a volume climax (>=
    -- 3x the code's own normal amount). 6608 no_lone_jump_buy: NO BUY
    -- on an ETF jump the market did not join (< 5% of the universe the
    -- same way) — an up jump, or a down jump after an observed large
    -- rise. 6609 no_panic_sell: the usual rule BEYOND the jump day —
    -- NO SELL on an ETF NON-jump day whose close sits >= 3% below its
    -- EMA6 (the panic-sell state; ETFs revert to their short average).
    ('signal_sub_type', 6605, 'no_capitulation_sell', 6605),
    ('signal_sub_type', 6606, 'no_breakout_sell', 6606),
    ('signal_sub_type', 6607, 'no_climax_buy', 6607),
    ('signal_sub_type', 6608, 'no_lone_jump_buy', 6608),
    ('signal_sub_type', 6609, 'no_panic_sell', 6609),
    -- conflict no-action 6610..6611 (2026-12-16, user-directed
    -- "investigate strategy singleton custom no action, there are only
    -- a few no action signals, study more to populate more no action;
    -- ok to add compounding to study signal combination; study existing
    -- no action rules to understand general purposes of the no action
    -- which should be to avoid buy/sell with already missed
    -- opportunities"): the custom tier's CONFLICT no-action rules — the
    -- COMPOUNDING CANCEL lens as a mark. On a day a POSITIVE custom
    -- rule fired (open_close_gap / ema6_slope_gap /
    -- ema6_slope_deacceleration, the run's own fires), an OPPOSITE-side
    -- REGULAR-family signal (analysis_signals.history_signals,
    -- confidence >= 0) fired the SAME day on the same security; each
    -- rule blocks the action the custom rule fired at the fixed
    -- NEGATIVE confidence (-150bp) — the marked cohorts fail their own
    -- side's gate everywhere (the cofire study: a trigger with an
    -- opposite-side signal present measured worse in 26 of 28
    -- family-sides), the kept populations measure positive. 6610
    -- no_conflict_buy: NO BUY on a custom BUY fire the day a regular
    -- SELL signal fired (a top-tail day wearing the reversal's costume
    -- — the rebound is already gone; index -39bp date-equal on 5 of 6
    -- lenses, etf -40 / 6 of 6, stock -60 / 6 of 6). 6611
    -- no_conflict_sell: NO SELL on a custom SELL fire the day a regular
    -- BUY signal fired (a washout day — the exit's top is behind it;
    -- index -39bp date-equal 6 of 6, etf -85 t -12.8, stock -128
    -- t -12.1). The same-side co-fire is the CONFIRMATION control
    -- (never a mark); the lateness states (extreme age, prev-window
    -- distance, day chase, self recency) measured out.
    ('signal_sub_type', 6610, 'no_conflict_buy', 6610),
    ('signal_sub_type', 6611, 'no_conflict_sell', 6611),
    -- options_vix 6700+ (2026-12-15, the options -> underlying study,
    -- docs/options_to_underlying_signal_study_2026-12-15.md): the
    -- vol-index (VIX-style, analysis.options_vol_index) panic rules on
    -- the UNDERLYING. 6700 ovix_atr_vol (BUY): the day move <= -1.5 x
    -- its ATR20 WITH a vol response (the 5-session vol change >
    -- +10%) — the only rule whose options leg is proven by a
    -- same-event price-only twin; 6701 ovix_spike (BUY): the
    -- 5-session vol change >= +20% gated by realized vol elevated
    -- (rv_20's trailing-20 z > -0.5); 6702 ovix_zlo (SELL, exit
    -- timing): the stored vol_z_20 < -1.5 (the vol collapse); 6703
    -- ovix_panic_peak (BUY): a statistical vol extreme reached by a
    -- significant rise on a down leg — the stored vol_z_20 >= 2.0 with
    -- the vol change > +10% and the close below its 5-sessions-ago
    -- close (2026-12-17 peak reshape: the former prior-120-session max
    -- x 1.02 level bar was an all-time-high test that missed every
    -- spike below the ATH)
    ('signal_sub_type', 6700, 'ovix_atr_vol', 6700),
    ('signal_sub_type', 6701, 'ovix_spike', 6701),
    ('signal_sub_type', 6702, 'ovix_zlo', 6702),
    ('signal_sub_type', 6703, 'ovix_panic_peak', 6703),
    -- 6704 ovix_euphoria_peak (2026-12-16, user-directed "on vix peak
    -- must consider buy or sell if underlying observed significant rise
    -- or fall" — the peak's SELL flag, the panic peak's mirror): a
    -- statistical vol extreme reached by a significant rise on an UP
    -- leg — the stored vol_z_20 >= 2.0 with the 5-session vol change
    -- > +10% and the close ABOVE its level 5 options sessions ago
    -- (the bar re-measured 2026-12-17 from the vol-ATH level to the
    -- z-extreme test) — OBSERVATIONAL wait rows (the standalone SELL
    -- measured out twice: the 2026-10 study -9.12%/event hit 0%; the
    -- 2026-12-17 re-measure -1.31%/event hit 52% — tops continue)
    -- whose value is the consider-sell flag on the chart and a
    -- sell-side WINDOW PARTNER of the compounding pass
    -- (compounding.config OBSERVATION_SIDE; never a twin bearer)
    ('signal_sub_type', 6704, 'ovix_euphoria_peak', 6704),
    -- options_wall 6800+ (2026-12-15, the same study): the strike-wall
    -- breaches — the close crossing the largest near-term (<= 45 DTE)
    -- open-interest strike (analysis.options_wall_gex_stats) — as
    -- OBSERVATIONAL wait rows: no wall event clears the bar in any
    -- split (the breach reads ~0 on the house blend), so the family
    -- records the context flags and never trades. 6800 ow_put_breach:
    -- the close crosses BELOW the put wall; 6801 ow_call_breach: the
    -- close crosses ABOVE the call wall
    ('signal_sub_type', 6800, 'ow_put_breach', 6800),
    ('signal_sub_type', 6801, 'ow_call_breach', 6801),
    -- 6802+ (2026-12-17, the options_wall rule-design study
    -- docs/options_wall_rules_study_2026-12-17.md — user-approved
    -- trading promotion for rules that clear the house bar): 6802
    -- ow_exit_flush_low is the study's ONE TRADING graduate — the
    -- OI-mass corridor's EXIT_LOW day graded FLUSH (options_bands
    -- exit_class, dev_z >= 1.5) is the capitulation snap-back: 15
    -- index events +1.64% blend 73% hit t 2.34, both halves positive,
    -- all fall-trend, while the NOISE twin continues (-0.90% t
    -- -2.34); 6803 ow_exit_noise_low is that NOISE twin as an
    -- OBSERVATIONAL wait row (the continuation flag, sell-side window
    -- partner; the effect mean-reverts by 60d); 6804 ow_put_reclaim /
    -- 6805 ow_call_relose complete the breach lifecycle (the close
    -- back inside the wall after a breach) as wait rows — the put
    -- reclaim reads +0.24% 5/7 years on the index (below the t bar,
    -- inverted on the 1.5-year ETF sample)
    ('signal_sub_type', 6802, 'ow_exit_flush_low', 6802),
    ('signal_sub_type', 6803, 'ow_exit_noise_low', 6803),
    ('signal_sub_type', 6804, 'ow_put_reclaim', 6804),
    ('signal_sub_type', 6805, 'ow_call_relose', 6805),
    -- no-action 7000+ (2026-12-13, user-directed "migrate them out to
    -- as independent sub signal type rules ... follow the same set up
    -- logic as a proper rule as typical buy/sell signals but it is for
    -- no action with negative confidence score"): the INVALIDATION
    -- rules of engines/no_action as their OWN signal_sub_type under
    -- the family they invalidate (signal_type stays the family). Code
    -- = 7000 + the retired no_action_reason code (the overlay table's
    -- reason vocabulary — analysis_signals.no_action_signals retired
    -- with the migration; only the ACTIVE rules of
    -- NO_ACTION_ACTIVE_RULES carry codes; the declined buy/sell side
    -- rides the row's action + the NEGATIVE confidence, the ✕-crossed
    -- NO BUY / NO SELL conventions). 7019 stays reserved for the
    -- implemented-but-inactive ma_orderly_bounce_buy.
    -- 7007 rf_squeeze_break (rf_break, NO BUY): roof/floor break out
    -- of a compressed 20-row close range (false breakout, floor side)
    ('signal_sub_type', 7007, 'rf_squeeze_break', 7007),
    -- 7008 rsi_squeeze_buy (mov_rsi, NO BUY): bottom-tail breach out
    -- of a compressed 60-row close range
    ('signal_sub_type', 7008, 'rsi_squeeze_buy', 7008),
    -- 7009 mom_squeeze_buy (momentum, NO BUY): bottom-tail log-return
    -- breach out of a compressed 20-row close range
    ('signal_sub_type', 7009, 'mom_squeeze_buy', 7009),
    -- 7010 rebound_squeeze_buy (rebound, NO BUY): capitulation /
    -- reclaim trigger out of a compressed 20-row close range
    ('signal_sub_type', 7010, 'rebound_squeeze_buy', 7010),
    -- 7011 crowd_squeeze_buy (crowdedness, NO BUY): crowd trigger on
    -- an index in a compressed 20-row close range
    ('signal_sub_type', 7011, 'crowd_squeeze_buy', 7011),
    -- 7012 rsi_quiet_sell (mov_rsi, NO SELL): top-tail breach in a
    -- volatility contraction (a drift, not a blow-off)
    ('signal_sub_type', 7012, 'rsi_quiet_sell', 7012),
    -- 7013 boll_quiet_sell (bollinger, NO SELL): +k band pierce in a
    -- volatility contraction
    ('signal_sub_type', 7013, 'boll_quiet_sell', 7013),
    -- 7014 ma_quiet_sell (ma_cross, NO SELL): failed-rally / washout
    -- sell in a volatility contraction (ma20_retest scope)
    ('signal_sub_type', 7014, 'ma_quiet_sell', 7014),
    -- 7015 macd_quiet_sell (macd, NO SELL): cross-down in a
    -- volatility contraction
    ('signal_sub_type', 7015, 'macd_quiet_sell', 7015),
    -- 7016 macd_tiny_cross (macd, NO BUY): cross-up whose |histogram|
    -- is a rounding-scale share of price
    ('signal_sub_type', 7016, 'macd_tiny_cross', 7016),
    -- 7017 rsi_chop_sell (mov_rsi, NO SELL): top-tail breach in a
    -- range-bound market (low Kaufman efficiency — oscillation
    -- without net travel)
    ('signal_sub_type', 7017, 'rsi_chop_sell', 7017),
    -- 7018 rebound_volcontr_buy (rebound, NO BUY): capitulation
    -- trough-break in a volatility lull (rv20 contracted against rv60)
    ('signal_sub_type', 7018, 'rebound_volcontr_buy', 7018),
    -- 7020 rf_floor_quiet_buy (rf_break, NO BUY): floor-side
    -- roof/floor break in a volatility contraction (a drift through
    -- the floor, not a washout)
    ('signal_sub_type', 7020, 'rf_floor_quiet_buy', 7020),
    -- 7021 mom_lone_buy (momentum, NO BUY): a momentum bottom-tail
    -- breach that is the market's only one that day (no participation
    -- — an idiosyncratic dip)
    ('signal_sub_type', 7021, 'mom_lone_buy', 7021),
    -- 7022 mom_lone_sell (momentum, NO SELL): a momentum top-tail
    -- breach that is the market's only one that day (an idiosyncratic
    -- pop)
    ('signal_sub_type', 7022, 'mom_lone_sell', 7022),
    -- 7023 rsi_lone_buy (mov_rsi, NO BUY): an RSI bottom-tail breach
    -- that is the market's only one that day (no participation)
    ('signal_sub_type', 7023, 'rsi_lone_buy', 7023),
    -- 7024 crowd_lone_sell (crowdedness, NO SELL): a crowd pile-in /
    -- euphoria sell that at most 3 indices fire that day (a one-name
    -- crowd reading)
    ('signal_sub_type', 7024, 'crowd_lone_sell', 7024),
    -- 7025 ma_thin_turnover_buy (ma_cross, NO BUY, DORMANT): a
    -- ma252_gap deep-gap trigger on thin turnover (day amount < 70%
    -- of its 252d turnover MA — no participants)
    ('signal_sub_type', 7025, 'ma_thin_turnover_buy', 7025),
    -- 7026 macd_panic_sell (macd, NO SELL): a cross-down inside the
    -- panic window (vol expanded vs rv60 AND a 60-row decline — the
    -- Daniel-Moskowitz state; MACD lags, the rebound harvests)
    ('signal_sub_type', 7026, 'macd_panic_sell', 7026),
    -- 7027 crowd_lone_washout_buy (crowdedness, NO BUY): a
    -- tech-washout trigger that at most 5 indices fire that day (one
    -- pool's idiosyncratic hot-set collapse)
    ('signal_sub_type', 7027, 'crowd_lone_washout_buy', 7027),
    -- 7028 crowd_quiet_sell (crowdedness, NO SELL): a tech-euphoria
    -- sell in a volatility contraction (rv20 below its trailing-year
    -- mean — a drift, not a blow-off)
    ('signal_sub_type', 7028, 'crowd_quiet_sell', 7028),
    -- analysis_cache_kind: analysis_signals.analysis_cache.kind — the
    -- generic intermediate-result cache's tenant (which analysis owns
    -- the row's cache jsonb)
    ('analysis_cache_kind', 0, 'boost_derivation', 0),
    -- portfolio_type (2026-10-18): the kind of PORTFOLIO a
    -- analysis_signals.portfolio_signal_rules row groups — the
    -- portfolio tier's own vocabulary (NOT the signal family: the
    -- type says what the code IS as a portfolio, and one type can
    -- outlive family renames). 0 neg_corr_hedge_pair = the two-leg
    -- long–long negatively-correlated hedge pair (code 'A~B',
    -- lexicographic — the hedge_pairs family's universe)
    ('portfolio_type', 0, 'neg_corr_hedge_pair', 0),
    -- portfolio_sub_type (2026-10-25): WHICH PORTFOLIO RULE the row is
    -- within its portfolio_type — one row per (code, portfolio_type,
    -- portfolio_sub_type) since the split (the merged single row per
    -- pair carried both rules' subs under one rule_params.subs before).
    -- Selected by the row's own orchestrating signal_sub_type:
    -- 0 trio_wash = hp_entry_trio (all three curves in their own RSI
    --   capitulation tails the same day, bought through the pair);
    -- 1 spread = hp_entry_spread + hp_exit_spread (the long-short
    --   spread curve in its own RSI bottom/top tail — one buy one
    --   sell). The registered mov_rsi cells (rsi{w}_{p}pct, the
    --   is_in_portfolio TRUE tier) map INTO these rows through
    --   signal_rule_ids only — they never are portfolio rows themselves.
    -- 2 debt_wash = hp_debt_wash (2026-11-29, the DEBT mode — the pair's
    --   TWO legs since the same-day two-leg refactor: a broad-market
    --   index in its own RSI capitulation tail while the ChinaBond yield
    --   leg — the treasury curve at 1Y/5Y/10Y/30Y or a credit curve at
    --   its tenor — rallies, its yield at or below kσ under its trailing
    --   20-row mean — the index bought with the yield leg as the hedge;
    --   pair code '<index>~<curve>_<tenor>').
    -- 3 debt_blowoff = hp_debt_blowoff (2026-12-02, the both-directions
    --   rule — the wash's MIRROR on its OWN portfolio row: SELL the
    --   index at its RSI blow-off TOP tail under the yield-SPIKE anchor
    --   (the selloff rungs / the recently-low entry), BUY the bond;
    --   pair code '<index>~<curve>_<tenor>').
    ('portfolio_sub_type', 0, 'trio_wash', 0),
    ('portfolio_sub_type', 1, 'spread', 1),
    ('portfolio_sub_type', 2, 'debt_wash', 2),
    ('portfolio_sub_type', 3, 'debt_blowoff', 3);

-- no_action_reason (2026-11-18): the NO-ACTION overlay tier's
-- reason vocabulary — analysis_signals.no_action_signals.
-- reason_code, WHY a FIRED POSITIVE day carries the day-level
-- negative-confidence mark (engines/no_action, the sibling of the
-- reject tier's negative cell means). The mark advises against the
-- row's OWN action at that price, never the inverse.
INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- 0 fatigue (cross-family): >= N DISTINCT FIRED DAYS of the
    -- (code, signal_type, action) within the trailing window of
    -- the code's own traded rows — genuine chop (the bar crossed
    -- and re-crossed); the marginal signal in the burst adds no
    -- information the first N did not carry
    ('no_action_reason', 0, 'fatigue', 0),
    -- 1 rsi_bandwalk_sell (mov_rsi, NO SELL): a top-tail trigger
    -- mid-rise with a positively-agreeing Kaufman guard — the band
    -- walk; overbought persists while trending (tops continue, the
    -- sell side pooled negative for every window)
    ('no_action_reason', 1, 'rsi_bandwalk_sell', 1),
    -- 2 boll_squeeze_breakdown (bollinger, NO BUY): a -k breach out
    -- of a squeezed band — compression -> breakdown CONTINUES
    -- (measured 2026-10-16, pooled -0.15%): a momentum event
    -- wearing a mean-reversion costume
    ('no_action_reason', 2, 'boll_squeeze_breakdown', 2),
    -- 3 boll_bandwalk_sell (bollinger, NO SELL): a +k breach riding
    -- an EXPANDING band with a rising SMA20 — Bollinger's own
    -- band-walk warning, continuation not exhaustion
    ('no_action_reason', 3, 'boll_bandwalk_sell', 3),
    -- 4 ma_whipsaw (ma_cross, NO BUY): a reclaim inside a recent
    -- below->above flip chop — a range wearing a new run
    ('no_action_reason', 4, 'ma_whipsaw', 4),
    -- 5 rebound_pe_deadzone (rebound, NO BUY): a capitulation
    -- trigger at MIDDLE PE — the 2026-10-26 barbell's dead zone
    -- (cheap20 +6.64% fwd20 / rich20 +6.46% fwd60 / middle no
    -- 60d edge)
    ('no_action_reason', 5, 'rebound_pe_deadzone', 5),
    -- 6 macd_chop (macd, NO BUY / NO SELL): a noise-scale cross
    -- (|histogram| below its own trailing p25) inside rapid
    -- cross-flip alternation — the whipsaw remainder past the K=5
    -- absorb
    ('no_action_reason', 6, 'macd_chop', 6),
    -- 7-16: the QUIET-MARKET rules (2026-11-27, the per-family noise
    -- study docs/no_action_noise_study_2026-11-27.md) — the noise
    -- state is a QUIET market: a trigger out of a COMPRESSED close
    -- range (buys) or inside a VOLATILITY CONTRACTION (sells)
    -- 7 rf_squeeze_break (rf_break, NO BUY): a confirmed roof/floor
    -- break out of a compressed 20-row close range — a false
    -- breakout, a range wearing a breakout costume
    ('no_action_reason', 7, 'rf_squeeze_break', 7),
    -- 8 rsi_squeeze_buy (mov_rsi, NO BUY): a bottom-tail breach out
    -- of a compressed 60-row close range — no displacement behind
    -- the capitulation reading
    ('no_action_reason', 8, 'rsi_squeeze_buy', 8),
    -- 9 mom_squeeze_buy (momentum, NO BUY): a bottom-tail log-return
    -- breach out of a compressed 20-row close range — a drift
    -- wearing a capitulation costume
    ('no_action_reason', 9, 'mom_squeeze_buy', 9),
    -- 10 rebound_squeeze_buy (rebound, NO BUY): a capitulation /
    -- reclaim trigger out of a compressed 20-row close range — a
    -- quiet-market rebound
    ('no_action_reason', 10, 'rebound_squeeze_buy', 10),
    -- 11 crowd_squeeze_buy (crowdedness, NO BUY): a crowd drain /
    -- floor / washout BUY on an index in a compressed 20-row close
    -- range — the pool reading says nothing about a still index
    ('no_action_reason', 11, 'crowd_squeeze_buy', 11),
    -- 12 rsi_quiet_sell (mov_rsi, NO SELL): a top-tail breach while
    -- realized volatility is contracted against its trailing-year
    -- level — a drift, not a blow-off
    ('no_action_reason', 12, 'rsi_quiet_sell', 12),
    -- 13 boll_quiet_sell (bollinger, NO SELL): a +k band pierce in
    -- a volatility contraction — nothing stretched, no top to exit
    ('no_action_reason', 13, 'boll_quiet_sell', 13),
    -- 14 ma_quiet_sell (ma_cross, NO SELL): a failed-rally / washout
    -- sell in a volatility contraction — a drift through the MA,
    -- not a rollover
    ('no_action_reason', 14, 'ma_quiet_sell', 14),
    -- 15 macd_quiet_sell (macd, NO SELL): a cross-down in a
    -- volatility contraction — a bearish cross born of a drift
    ('no_action_reason', 15, 'macd_quiet_sell', 15),
    -- 16 macd_tiny_cross (macd, NO BUY): a cross-up whose
    -- |histogram| is a rounding-scale share of price — the lines
    -- barely separated, the cross is numerically meaningless
    ('no_action_reason', 16, 'macd_tiny_cross', 16),
    -- 17 rsi_chop_sell (mov_rsi, NO SELL — 2026-11-27 second batch): a
    -- top-tail breach while the price path is RANGE-BOUND (a low
    -- Kaufman efficiency ratio: |net change| / path length) — the
    -- curve oscillates without net travel, the exhaustion reading is
    -- a drift
    ('no_action_reason', 17, 'rsi_chop_sell', 17),
    -- 18 rebound_volcontr_buy (rebound, NO BUY — 2026-11-27 second
    -- batch): a CAPITULATION trough break while the 20-row realized
    -- volatility is contracted against its own 60-row level (a
    -- volatility lull) — a capitulation is a volatility event, a
    -- quiet trough break is a drift wearing a capitulation costume
    ('no_action_reason', 18, 'rebound_volcontr_buy', 18),
    -- 19 ma_orderly_bounce_buy (ma_cross, NO BUY — 2026-11-27 third
    -- batch): an MA reclaim cross that is the FIRST BOUNCE of an
    -- ORDERLY DECLINE — a high Kaufman efficiency ratio over 20 rows
    -- with a net down move: the slide through the MA runs on, the
    -- bounce is early
    ('no_action_reason', 19, 'ma_orderly_bounce_buy', 19),
    -- 20 rf_floor_quiet_buy (rf_break, NO BUY — 2026-11-27 third batch):
    -- a FLOOR-side roof/floor break while the 20-row realized
    -- volatility is contracted against its trailing-year level — a
    -- drift through the floor, not a washout (the roof side's best
    -- cohort under the same state — never a rule there)
    ('no_action_reason', 20, 'rf_floor_quiet_buy', 20),
    -- 21-24: the MARKET-PARTICIPATION rules (2026-11-27 fourth batch)
    -- — a trigger the market did not join: the code is among the very
    -- few indices firing that action that day (an index signal's edge
    -- is the market-wide move; a lone trigger is an idiosyncratic
    -- move). The count is taken over the run's own fired rows
    -- 21 mom_lone_buy (momentum, NO BUY): a bottom-tail breach
    -- that is the market's ONLY one that day (<= 1 index)
    ('no_action_reason', 21, 'mom_lone_buy', 21),
    -- 22 mom_lone_sell (momentum, NO SELL): a top-tail breach that is
    -- the market's only one that day (<= 1 index)
    ('no_action_reason', 22, 'mom_lone_sell', 22),
    -- 23 rsi_lone_buy (mov_rsi, NO BUY): an RSI bottom-tail breach that
    -- is the market's only one that day (<= 1 index)
    ('no_action_reason', 23, 'rsi_lone_buy', 23),
    -- 24 crowd_lone_sell (crowdedness, NO SELL): a pile-in / euphoria
    -- sell that at most 3 indices fire that day — a one-name crowd
    -- reading while the market is not there
    ('no_action_reason', 24, 'crowd_lone_sell', 24),
    -- 25 ma_thin_turnover_buy (ma_cross, NO BUY — 2026-11-28, the
    -- turnover seam): a ma252_gap deep-gap trigger on THIN TURNOVER —
    -- the day's trading_amount below 70% of its own 252d turnover MA
    -- (analysis.mov_ave_trading_amt): a deep gap on an index nobody
    -- is trading has no displacement behind it
    ('no_action_reason', 25, 'ma_thin_turnover_buy', 25),
    -- 26 macd_panic_sell (macd, NO SELL — 2026-11-28, the
    -- macd_cross_dn rule-type study): a cross-down inside the
    -- Daniel-Moskowitz PANIC window — rv20/rv60-1 at/above the high
    -- bar AND a 60-row net decline; MACD lags an exhausted decline
    -- and the blend harvests the rebound
    ('no_action_reason', 26, 'macd_panic_sell', 26),
    -- 27 crowd_lone_washout_buy (crowdedness, NO BUY — 2026-11-28, the
    -- tech_washout rule-type study): a tech-washout trigger that at
    -- most 5 indices fire that day — ONE pool's idiosyncratic hot-set
    -- collapse, not a market washout
    ('no_action_reason', 27, 'crowd_lone_washout_buy', 27),
    -- 28 crowd_quiet_sell (crowdedness, NO SELL — 2026-11-28, the
    -- tech_euphoria rule-type study): a tech-euphoria sell while the
    -- index's realized volatility is contracted against its trailing
    -- year (rv20 / yearly mean - 1 < -0.35) — a euphoria reading born
    -- of a drift, not a blow-off (the pile-in sells are never marked)
    ('no_action_reason', 28, 'crowd_quiet_sell', 28);

