-- ============================================================================
--  static.label_dim seed — MARKET STATE vocabularies
--
--  What the market / a price leg is doing: the regime split, the
--  indicator-band side, and the price-vs-amt signed price speed and
--  volume state. Owning tables: stats.market_regimes /
--  market_regime_spans, analysis.mov_ave_price_vs_amt, and the signal
--  tables (side = the curve/threshold bucket side).
-- ============================================================================

INSERT INTO static.label_dim (domain, code, label, sort_order) VALUES
    -- regime: code order == builds.market_regimes REGIMES tuple ==
    -- lexicographic label order (ORDER BY code == ORDER BY label)
    ('regime',     0, 'calm',   0),
    ('regime',     1, 'hot',    1),
    ('regime',     2, 'panic',  2),
    ('regime',     3, 'quiet',  3),
    -- 4 = the POOLED population (no regime split): the per-key curve
    -- fitted over ALL the cell's triggers regardless of regime, and —
    -- since 2026-10-12 — every ma_cross row (thresholds + history too:
    -- the family is regime-FREE, each config registers exactly ONE
    -- pooled bucket)
    ('regime',     4, 'all',    4),
    -- side: the bucket's own side of the indicator
    ('side',       0, 'top',    0),
    ('side',       1, 'bottom', 1),
    -- side (extended): flat is the price-vs-amt registry's mid band only
    ('side',       2, 'flat',   2),
    -- px_speed: price-vs-amt price leg, signed semantic order
    ('px_speed',   0, 'sharp_dn', 0),
    ('px_speed',   1, 'slow_dn',  1),
    ('px_speed',   2, 'flat',     2),
    ('px_speed',   3, 'slow_up',  3),
    ('px_speed',   4, 'sharp_up', 4),
    -- vol_state: price-vs-amt volume leg
    ('vol_state',  0, 'shrink', 0),
    ('vol_state',  1, 'normal', 1),
    ('vol_state',  2, 'heavy',  2),
    -- spread_verdict: analysis.mov_ave_spreads_detail
    -- {price_vs_ma,ma5_vs_ma}{W}_verdict — the day's MA-spread gap
    -- sitting in its own trailing-252d percentile tails (top/bottom
    -- decile = stretched; the middle band = neutral), signed semantic
    -- order like px_speed
    ('spread_verdict', 0, 'stretched_low',  0),
    ('spread_verdict', 1, 'neutral',        1),
    ('spread_verdict', 2, 'stretched_high', 2),
    -- ma_alignment: analysis.mov_ave_spreads_detail.alignment_state —
    -- the five-leg MA-chain verdict (close>ma5>ma20>ma60>ma120>ma252):
    -- all five legs positive = bullish 多头排列, all negative = bearish
    -- 空头排列, anything between = mixed 纠缠; NULL score (insufficient
    -- MA history) stores NULL, never a code
    ('ma_alignment', 0, 'bearish', 0),
    ('ma_alignment', 1, 'mixed',   1),
    ('ma_alignment', 2, 'bullish', 2),
    -- ohlcv_input: WHICH of the OHLCV inputs a daily bar's SOURCE
    -- carries — analysis.mov_ave_money_flow.input_mode (the money_flow
    -- step stamps every row; the Short-Term Movs pick strip disables
    -- the money-flow indicators a security cannot compute). Code order
    -- = most complete first. high/low count as published only when
    -- real (not the synthesized is_ohl_estimated rows, where high =
    -- low = close); volume is the house trading_amount (成交额),
    -- present when > 0. 0 ohlcv = OHLC + volume; 1 close_volume =
    -- close + volume (high/low missing or synthesized); 2 ohlc_only =
    -- OHLC without volume; 3 close_only = the close alone.
    ('ohlcv_input', 0, 'ohlcv',        0),
    ('ohlcv_input', 1, 'close_volume', 1),
    ('ohlcv_input', 2, 'ohlc_only',    2),
    ('ohlcv_input', 3, 'close_only',   3),
    -- roof_floor_method: how a roof/floor (resistance/support) level is
    -- quantitatively estimated — analysis.mov_ave_spreads_roof_floor_
    -- estimates.method. Registry order = the pipeline's method registry
    -- (roof_floor_estimate/methods); 5 median is the cross-method
    -- consensus row (median of 0..4), kept in the same domain so scans
    -- stay single-table.
    ('roof_floor_method', 0, 'trendline', 0),
    ('roof_floor_method', 1, 'donchian',  1),
    ('roof_floor_method', 2, 'quantile',  2),
    ('roof_floor_method', 3, 'channel',   3),
    ('roof_floor_method', 4, 'boll',      4),
    ('roof_floor_method', 5, 'median',    5),
    -- extreme_leg: analysis.mov_ave_spreads_roof_and_floor_lines.
    -- rise_over_period / fall_over_period — the state of the price leg
    -- away from the whole-window extreme the column is anchored on
    -- (rise: the period window's lowest valid close; fall: the highest).
    -- 1 extending = the close has moved off the extreme (risen above the
    -- trough / fallen below the peak); 0 at_extreme = the close sits
    -- exactly ON the extreme (today is the trough/peak, or price
    -- returned to it). One domain serves both columns: the column picks
    -- the reading (rise 1 = rising, fall 1 = falling).
    ('extreme_leg', 0, 'at_extreme', 0),
    ('extreme_leg', 1, 'extending',  1),
    -- rf_rebound_outcome: analysis.mov_ave_spreads_roof_floor_rebounds.
    -- outcome — the rebound-audit branch of a recorded extreme (the
    -- 2026-10 retest study). Registry order = the audit's funnel order
    -- (no rebound -> never retested -> held/broken/unresolved).
    ('rf_rebound_outcome', 0, 'no_rebound',     0),
    ('rf_rebound_outcome', 1, 'never_retested', 1),
    ('rf_rebound_outcome', 2, 'held',           2),
    ('rf_rebound_outcome', 3, 'broken',         3),
    ('rf_rebound_outcome', 4, 'unresolved',     4),
    -- rf_leg_side: analysis_composites.rise_fall_legs /
    -- rise_fall_reliefs (side) — the Rise/Fall Asymmetry composite's
    -- zigzag leg direction (2026-12-18). A leg is a confirmed
    -- >=5% close swing between alternating pivots; its reliefs are the
    -- >=2% moves against the leg closed by a later new leg extreme
    -- (fall: relief rallies; rise: pullbacks).
    ('rf_leg_side', 0, 'rise', 0),
    ('rf_leg_side', 1, 'fall', 1),
    -- rf_speed_state: analysis_composites.rise_fall_daily
    -- (speed_state) — the write-time classification of the window's
    -- speed_ratio (median rise-leg speed / median |fall-leg speed|,
    -- bp/trading day): 0 fall_fast = the code's falls run sharper than
    -- its rises (speed_ratio < 0.85), 1 balanced (0.85-1.15), 2
    -- rise_fast = sharp-rise / slow-fall (the A-share "elevator up,
    -- stairs down" shape, speed_ratio > 1.15).
    ('rf_speed_state', 0, 'fall_fast', 0),
    ('rf_speed_state', 1, 'balanced',  1),
    ('rf_speed_state', 2, 'rise_fast', 2),
    -- rf_relief_state: analysis_composites.rise_fall_daily
    -- (relief_state) — the write-time classification of the window's
    -- retracement_frac (relief moves / |leg move| over fall legs): 0
    -- one_way = falls retrace under 10% (capitulation-style one-way
    -- declines), 1 mild_relief (10-30%), 2 choppy = heavy relief
    -- rallies sold into (over 30% of the fall's path retraced —
    -- supply-overhang grind).
    ('rf_relief_state', 0, 'one_way',     0),
    ('rf_relief_state', 1, 'mild_relief', 1),
    ('rf_relief_state', 2, 'choppy',      2),
    -- valuation_type: analysis.valuation / analysis.valuation_rules /
    -- analysis.valuation_performance (valuation_type) — the VALUATION
    -- TYPE of the Signals Valuation page (its type pick): WHICH valuation
    -- measure the curve / the rule reads (2026-12-06). Equity scopes
    -- write pe, pe_ratio and equity_bond_premium; debt curves write both
    -- spreads and bond_equity_premium (cgb: no spread to itself —
    -- spread to its own curve is degenerate).
    ('valuation_type', 0, 'pe',               0),
    ('valuation_type', 1, 'spread_treasury',  1),
    ('valuation_type', 2, 'spread_policy',    2),
    -- 3 pe_ratio (2026-12-07): the PE RATIO vs benchmark — the security's
    -- raw PE over the SSE Composite's (000001) raw PE on the same date
    -- (analysis.pe_ratio, built by analysis.pe_and_dividends' pe stage).
    -- > 1 = valued richer than the broad market, < 1 = cheaper; the
    -- equity scopes' second metric (imported verbatim, never re-derived).
    ('valuation_type', 3, 'pe_ratio',         3),
    -- 4 equity_bond_premium (2026-12-07, 股债性价比): the EQUITY side of
    -- the equity-bond premium — the security's earnings yield (100 / PE)
    -- minus the 10Y ChinaBond treasury yield (stats.debt_treasury's
    -- cb_10y, the debt_analytics equity-premium step's risk-free leg),
    -- basis points; the equity scopes' third metric. HIGH = equities
    -- cheap vs bonds (the rule's cheap side), LOW / negative = bonds
    -- favored.
    ('valuation_type', 4, 'equity_bond_premium', 4),
    -- 5 bond_equity_premium (2026-12-07, 债股性价比): the REVERSE premium
    -- for the ChinaBond debt curves — the series' raw yield minus the SSE
    -- Composite's (000001) earnings yield (100 / its analysis.pe PE),
    -- basis points; the debt scope's third metric. HIGH = the bond cheap
    -- vs equities (the rule's cheap side).
    ('valuation_type', 5, 'bond_equity_premium', 5),
    -- valuation_sub_type: analysis.valuation_rules /
    -- analysis.valuation_performance (valuation_sub_type) — WHICH RULE
    -- under the valuation type (2026-12-06): one rule = one valuation
    -- curve. level = the type's raw level curve, no parameter.
    ('valuation_sub_type', 0, 'level', 0),
    -- valuation_horizon: analysis.valuation_performance (horizon) — the
    -- FORECAST HORIZON of the valuation evaluation (2026-12-06): over
    -- how many rows after an entry the forward high / low are measured
    -- (252 / 504 / 756 / 1260 rows — the 252-rows-a-year convention).
    ('valuation_horizon', 0, '1y', 0),
    ('valuation_horizon', 1, '2y', 1),
    ('valuation_horizon', 2, '3y', 2),
    ('valuation_horizon', 3, '5y', 3),
    -- valuation_side: analysis.valuation_performance (side) — the
    -- VALUATION SIDE of the entries an evaluation snapshot measures
    -- (2026-12-06: valuation does not trigger buy/sell — a rule's reading
    -- carries sides). cheap = the outer zone of the own-history rank at
    -- the rule's cheap end (PE: the low end; a spread: the HIGH end),
    -- expensive = the outer zone at the other end.
    ('valuation_side', 0, 'cheap',     0),
    ('valuation_side', 1, 'expensive', 1),
    -- valuation_target: analysis.valuation_performance (target) — WHICH
    -- CURVE an evaluation snapshot measures the forward high / low on
    -- (2026-12-07, user-directed "add another dim for underlying curve"):
    -- curve = the rule's own valuation curve (the PE level, a spread
    -- level), underlying = the security's UNDERLYING movement curve, no
    -- benchmark (the price chain / composite level on equity, the raw
    -- yield on debt — never the PE itself, never the spread offset).
    ('valuation_target', 0, 'curve',      0),
    ('valuation_target', 1, 'underlying', 1),
    -- risk_type: analysis_signals.risk / analysis_signals.risk_rules /
    -- analysis_signals.risk_performance (risk_type) — the RISK TYPE of
    -- the Signals Risks page (its type pick; 2026-12-08, the Valuation
    -- page's structural twin): WHICH risk measure the curve / the rule
    -- reads. margin = the margin financing balance 融资余额 (the
    -- industry scope); roof_floor_gap = the Roof/Floor Gaps family
    -- (2026-12-12, imported from the MA-Spread page's Roof/Floor Gaps
    -- read — the close's position inside its trailing 252-session
    -- roof/floor close range, the two gap lines folded; the etf /
    -- index / stock scopes).
    ('risk_type', 0, 'margin', 0),
    ('risk_type', 1, 'roof_floor_gap', 1),
    -- 2 trend (2026-12-16, user-directed "study and implement the
    -- trending in continuous kernel for the top 20% percentile"): the
    -- TREND-STRUCTURE type — the risk reading of the security's own
    -- price-trend leg (analysis.trend_days). Sub type 10 leg_monotone =
    -- the leg's Kaufman-efficiency monotonicity — the continuous
    -- kernel's trending dim's curve (the equity scopes, the scopes
    -- analysis.trend_days classifies).
    ('risk_type', 2, 'trend', 2),
    -- risk_sub_type: analysis_signals.risk / risk_rules /
    -- risk_performance (risk_sub_type) — WHICH RULE under the risk
    -- type, and (2026-12-12, user-directed "under the Roof/Floor Gaps
    -- implement another sub type for slope, keep the current range
    -- position") a PK member of analysis_signals.risk: the curve grain
    -- IS the rule grain, one curve + own-history rank per sub type.
    -- balance = the margin type's raw balance-level curve, no
    -- parameter; range_position_60d / range_position_120d /
    -- range_position_252d / range_position_504d = the roof_floor_gap
    -- type's close-in-range position curves, one per day range
    -- (2026-12-13, user-directed "for Roof/Floor Gaps · range
    -- position, also split to 60d, 120d, 252d and 504d to map
    -- Roof/Floor Gaps · slope" — the single-window `range_position`
    -- = code 1 retired with the split, its rows purged and rebuilt at
    -- the new codes; 0 = the window floor, 100 = the window roof), no
    -- parameter; slope_60d / slope_120d / slope_252d / slope_504d =
    -- the roof_floor_gap type's SIGNED SLOPE gauges, one per day
    -- range (2026-12-12, user-directed "the since extreme should have
    -- multiple days, e.g., 60d, 120d, 252d, 2y, etc, should build as
    -- in diff sub type rules per day range") — the pace off the
    -- active extreme of THAT window's roof/floor range, in % per
    -- session, no parameter. BOTH day-range families' codes ascend by
    -- window and map 1:1: 60d / 120d / 252d / 504d (2y).
    ('risk_sub_type', 0, 'balance', 0),
    -- 1 exchange_mean (2026-12-17, user-directed "add mean value of two
    -- exchanges' margin curve in every industry 2nd plot"): the margin
    -- type's MARKET-WIDE MEAN curve — the arithmetic mean of the two
    -- venues' official rz_balance totals on the dates BOTH publish, as
    -- its EMA6 + own-history trailing rank (756 / min 252). It rides NO
    -- rule row: it is the industry margin charts' reference overlay
    -- (the 2nd plot) and the continuous kernel's market-wide risk dim's
    -- curve, stored under the exchange scope's 'MEAN' code.
    ('risk_sub_type', 1, 'exchange_mean', 1),
    ('risk_sub_type', 2, 'slope_60d', 2),
    ('risk_sub_type', 3, 'slope_120d', 3),
    ('risk_sub_type', 4, 'slope_252d', 4),
    ('risk_sub_type', 5, 'slope_504d', 5),
    ('risk_sub_type', 6, 'range_position_60d', 6),
    ('risk_sub_type', 7, 'range_position_120d', 7),
    ('risk_sub_type', 8, 'range_position_252d', 8),
    ('risk_sub_type', 9, 'range_position_504d', 9),
    -- 10 leg_monotone (2026-12-16, the trend type's only sub type): the
    -- CURRENT rise/fall leg's Kaufman-efficiency monotonicity so far —
    -- |move from the leg's open| / sum|day moves| in (0, 1], carried
    -- from the leg's 3rd day on (a 1-2-day leg is trivially perfect);
    -- rows only on leg days, own-history trailing rank 756 / min 252.
    ('risk_sub_type', 10, 'leg_monotone', 10),
    -- risk_horizon: analysis_signals.risk_performance (horizon) — the
    -- FORECAST HORIZON of the risk evaluation: over how many rows after
    -- an entry the forward high / low are measured (252 / 504 / 756 /
    -- 1260 rows — the 252-rows-a-year convention).
    ('risk_horizon', 0, '1y', 0),
    ('risk_horizon', 1, '2y', 1),
    ('risk_horizon', 2, '3y', 2),
    ('risk_horizon', 3, '5y', 3),
    -- risk_side: analysis_signals.risk_performance (side) — the RISK
    -- SIDE of the entries a forecast run measures (risk does not
    -- trigger buy/sell — a rule's reading carries sides; user-directed
    -- 2026-12-11 "in analysis signals risks, the side is only named
    -- high/low" — the generic positional pair, the rule's own reading
    -- says what each end means). high = the outer zone of the
    -- own-history rank at the curve's HIGH end (the margin balance: the
    -- leveraged side — a heavy balance is leveraged), low = the outer
    -- zone at the LOW end (the deleveraged side).
    ('risk_side', 0, 'high', 0),
    ('risk_side', 1, 'low',  1),
    -- risk_target: analysis_signals.risk_performance (target) — WHICH
    -- CURVE a forecast run measures the forward high / low on:
    -- curve = the rule's own risk curve (the margin balance level),
    -- underlying = the security's UNDERLYING movement curve, no
    -- benchmark (the price chain / composite level — never the balance
    -- itself).
    ('risk_target', 0, 'curve',      0),
    ('risk_target', 1, 'underlying', 1),
    -- trend_regime_type: analysis_signals.trend_regimes_rules
    -- (trend_regime_type) — the TREND REGIME TYPE of the Trends & Regimes
    -- page (its type pick; 2026-12-14, describing the day signal meta with
    -- existing DB tables imported as underlying, no duplicate computation;
    -- the tier renamed from 'metadata' 2026-12-16):
    --   0 trend_regimes      = price trend state (analysis.trend_days) +
    --                          market volatility/volume regime
    --                          (stats.market_regimes);
    --   1 ma_chain_alignment = five-leg MA-chain alignment verdict and
    --                          score (analysis.mov_ave_spreads_detail).
    ('trend_regime_type', 0, 'trend_regimes',      0),
    ('trend_regime_type', 1, 'ma_chain_alignment', 1),
    -- trend_regime_sub_type: analysis_signals.trend_regimes_rules
    -- (trend_regime_sub_type) — WHICH RULE under the trend-regime type
    -- (one rule = one underlying day-meta dimension):
    --   0 trend     = price trend classification (analysis.trend_days);
    --   1 regime    = volatility/volume market regime (stats.market_regimes);
    --   2 alignment = five-leg MA-chain alignment
    --                 (analysis.mov_ave_spreads_detail).
    ('trend_regime_sub_type', 0, 'trend',     0),
    ('trend_regime_sub_type', 1, 'regime',    1),
    ('trend_regime_sub_type', 2, 'alignment', 2);
