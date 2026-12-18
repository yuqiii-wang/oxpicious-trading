/**
 * Closed-vocabulary label <-> SMALLINT code maps — the TypeScript mirror
 * of static.label_dim (database/sql/static/01_label_dim.sql).
 *
 * CONVERTED columns (regime / side / action / weighting / rank_side /
 * pool_size / aggregation_src / px_speed / vol_state / board /
 * sec_owner_type /
 * contract_type / option_type / sec_type in the analysis schema's
 * converted tables + stats.options_terms (option_type) + src_type in
 * monitor.src_data_audit) store their
 * SMALLINT code in the DB; this module maps
 * request params to codes for WHERE clauses and provides the SQL-side
 * decode for SELECT lists (rows stay string-typed — the UI contract is
 * unchanged). PENDING domains (skew_type / attribution_type /
 * trade_side) are vocabulary only — their columns
 * are still TEXT, so no decode/encode on them until converted.
 *
 * temp_scripts/check_label_dim.py asserts this mirror stays identical
 * to the DB table and the Python mirror (_common/labels.py).
 */

export type LabelDomain =
  | 'regime'
  | 'side'
  | 'signal_type'
  | 'signal_sub_type'
  | 'action'
  | 'debt_pb_rule'
  | 'debt_ss_rule'
  | 'oracle_action'
  | 'trend'
  | 'weighting'
  | 'rank_side'
  | 'pool_size'
  | 'aggregation_src'
  | 'pair_grain'
  | 'stock_change_bucket'
  | 'px_speed'
  | 'vol_state'
  | 'spread_verdict'
  | 'ma_alignment'
  | 'ohlcv_input'
  | 'valuation_type'
  | 'valuation_sub_type'
  | 'valuation_horizon'
  | 'valuation_side'
  | 'valuation_target'
  | 'risk_type'
  | 'risk_sub_type'
  | 'risk_horizon'
  | 'risk_side'
  | 'risk_target'
  | 'trend_regime_type'
  | 'trend_regime_sub_type'
  | 'board'
  | 'sec_owner_type'
  | 'sec_owner_sub_type'
  | 'holder_list_type'
  | 'stock_report_dividend_kind'
  | 'option_type'
  | 'skew_type'
  | 'contract_type'
  | 'macro_type'
  | 'asset_class'
  | 'macro_source'
  | 'credit_curve'
  | 'bond_tenor'
  | 'credit_rating'
  | 'cds_index'
  | 'sec_type'
  | 'src_type'
  | 'no_action_reason'
  | 'attribution_type'
  | 'trade_side'
  | 'forecast_direction'
  | 'kernel_state'
  | 'ext_resource'
  | 'ext_http_source'
  | 'ext_llm_provider'
  | 'secret_type'
  | 'secret_sub_type'
  | 'llm_modality'
  | 'db_instance'
  | 'db_replication_state'
  | 'db_write_flag'
  | 'db_stmt_kind'
  | 'backup_mode'
  | 'backup_status'
  | 'non_daily_state'
  | 'non_daily_run_state'
  | 'non_daily_chunk_state'
  | 'orchestration_plan_state'
  | 'orchestration_plan_basis'
  | 'caution_source'
  | 'caution_severity'
  | 'service_command'
  | 'progress_phase'
  | 'cache_watchdog_state'
  | 'host_health_mode'
  | 'progress_state'
  | 'analysis_cache_kind'
  | 'portfolio_type'
  | 'portfolio_sub_type'
  | 'roof_floor_method'
  | 'extreme_leg'
  | 'rf_rebound_outcome'
  | 'rf_leg_side'
  | 'rf_speed_state'
  | 'rf_relief_state'
  | 'research_logic'
  | 'prompt_type'
  | 'agent_context_kind'
  | 'langgraph_type'
  | 'agent_step_type'
  | 'agent_child_kind'
  | 'search_table'
  | 'news_category'
  | 'news_type'
  | 'provider_type'
  | 'fin_dict_polarity'
  | 'news_scope_kind'
  | 'news_source_class'
  | 'news_importance'
  | 'news_topic_kind'
  | 'news_trend_level'
  | 'news_image_state'
  | 'kw_category_type'
  | 'kw_market'
  | 'kw_pos'
  | 'kw_language'
  | 'kw_theme'
  | 'portfolio_mode'
  | 'portfolio_category'
  | 'training_stage'
  | 'holiday_kind'
  | 'holiday_name'
  | 'code_scope';

/** label -> code, per domain (mirror of static.label_dim). */
export const LABEL_CODE: Record<LabelDomain, Record<string, number>> = {
  regime: { calm: 0, hot: 1, panic: 2, quiet: 3, all: 4 },
  side: { top: 0, bottom: 1, flat: 2 },
  action: { buy: 0, sell: 1, wait: 2 }, // 2 wait (renamed from no_action 2026-10-16)
  // the Short-Term Movs debt Policy Bound's event classes (2026-12-13
  // density study, analysis.debt_policy_bound.event_rule): the
  // episode-first hysteresis machine on the yield−policy spread rank
  // (band_entry / band_entry_deep / hyst_exit / deep_test — see the
  // debt_pb_rule seed rows in 03_signal_detection.sql)
  debt_pb_rule: { band_entry: 0, band_entry_deep: 1, hyst_exit: 2, deep_test: 3 },
  // the Short-Term Movs debt Stock-Bond See-Saw's event classes
  // (2026-12-13 density study, analysis.debt_seesaw_signal.event_rule):
  // the yield-high turn ladder + the driver's gated blow-off-floor
  // rotation (see the debt_ss_rule seed rows)
  debt_ss_rule: { high_turn: 0, high_turn_deep: 1, high_turn_120: 2, blowoff_floor: 3 },
  // the hindsight ORACLE tier's action vocabulary (2026-11-19,
  // analysis.oracle_signals.action — DECOUPLED from the rule tier):
  // the perfect-foresight decision per 5-trading-day unit; 2 no_action
  // IS a decision (fluctuating forward path / extremum-gate fail),
  // never the rule tier's "not trading yet" wait
  oracle_action: { buy: 0, sell: 1, no_action: 2 },
  // the NO-ACTION overlay tier's reason vocabulary (2026-11-18,
  // analysis_signals.no_action_signals.reason_code): why a FIRED
  // POSITIVE day carries the day-level negative-confidence mark —
  // the mark advises against the row's OWN action at that price,
  // never the inverse
  no_action_reason: {
    fatigue: 0,                 // >= N distinct fired days of the (code, type, action) in the trailing window — chop
    rsi_bandwalk_sell: 1,      // NO SELL: top-tail trigger mid-rise with an agreeing guard (tops continue)
    boll_squeeze_breakdown: 2, // NO BUY: -k breach out of a squeezed band (compression -> breakdown continues)
    boll_bandwalk_sell: 3,     // NO SELL: +k breach riding an expanding band with a rising SMA20
    ma_whipsaw: 4,             // NO BUY: reclaim inside a below->above flip chop
    rebound_pe_deadzone: 5,    // NO BUY: capitulation at middle PE (the barbell dead zone)
    macd_chop: 6,              // NO BUY/SELL: noise-scale cross inside rapid alternation
    // 7-16: the QUIET-MARKET rules (2026-11-27, the per-family noise study)
    rf_squeeze_break: 7,       // NO BUY: roof/floor break out of a compressed 20-row close range (false breakout)
    rsi_squeeze_buy: 8,        // NO BUY: bottom-tail breach out of a compressed 60-row close range
    mom_squeeze_buy: 9,        // NO BUY: bottom-tail log-return breach out of a compressed 20-row close range
    rebound_squeeze_buy: 10,   // NO BUY: capitulation / reclaim trigger out of a compressed 20-row close range
    crowd_squeeze_buy: 11,     // NO BUY: crowd trigger on an index in a compressed 20-row close range
    rsi_quiet_sell: 12,        // NO SELL: top-tail breach in a volatility contraction (a drift, not a blow-off)
    boll_quiet_sell: 13,       // NO SELL: +k band pierce in a volatility contraction
    ma_quiet_sell: 14,         // NO SELL: failed-rally / washout sell in a volatility contraction
    macd_quiet_sell: 15,       // NO SELL: cross-down in a volatility contraction
    macd_tiny_cross: 16,       // NO BUY: cross-up whose |histogram| is a rounding-scale share of price
    rsi_chop_sell: 17,         // NO SELL: top-tail breach in a range-bound market (low Kaufman efficiency — oscillation without net travel)
    rebound_volcontr_buy: 18,  // NO BUY: capitulation trough-break in a volatility lull (rv20 contracted against rv60)
    ma_orderly_bounce_buy: 19, // NO BUY: MA reclaim cross that is the first bounce of an orderly decline (the bounce is early)
    rf_floor_quiet_buy: 20,    // NO BUY: floor-side roof/floor break in a volatility contraction (a drift through the floor, not a washout)
    mom_lone_buy: 21,          // NO BUY: a momentum bottom-tail breach that is the market's only one that day (no participation — an idiosyncratic dip)
    mom_lone_sell: 22,         // NO SELL: a momentum top-tail breach that is the market's only one that day (an idiosyncratic pop)
    rsi_lone_buy: 23,          // NO BUY: an RSI bottom-tail breach that is the market's only one that day (no participation)
    crowd_lone_sell: 24,       // NO SELL: a crowd pile-in / euphoria sell that at most 3 indices fire that day (a one-name crowd reading)
    ma_thin_turnover_buy: 25,  // NO BUY: a ma252_gap deep-gap trigger on thin turnover (day amount < 70% of its 252d turnover MA — no participants)
    macd_panic_sell: 26,       // NO SELL: a cross-down inside the panic window (vol expanded vs rv60 AND a 60-row decline — the Daniel-Moskowitz state; MACD lags, the rebound harvests)
    crowd_lone_washout_buy: 27,  // NO BUY: a tech-washout trigger that at most 5 indices fire that day (one pool's idiosyncratic hot-set collapse)
    crowd_quiet_sell: 28,        // NO SELL: a tech-euphoria sell in a volatility contraction (rv20 below its trailing-year mean — a drift, not a blow-off)
  },
  // the code's own trend classification in force for a signal_rules
  // cell (the PK member that makes rule_params per-PK; 2026-10-14;
  // rise/fall redefined 2026-10-15 as the RSI re-entry episodes —
  // 5 unknown the unclassified bucket, 4 'all' the POOLED stamp of
  // the sparse non-trend-split families, never a day state)
  trend: { top: 0, bottom: 1, rise: 2, fall: 3, all: 4, unknown: 5 },
  // analysis_signals family identifier (converted 2026-10-10)
  // options_wall (3) / options_vix (4): RETIRED 2026-12-09, RECLAIMED
  // 2026-12-15 by the re-designed families (sub type blocks 6700+ /
  // 6800+ below; the 2026-10 ow_* / ovix_* labels stay retired)
  // hp_rsi (8, 2026-10-18 two-layer merge): the hedge_pairs family's
  // RSI-sourced orchestration layer — the components' existing rsi
  // signal rules (type 0) are the source, orchestrated into
  // hp_entry_legs_rsi / hp_exit_mkt_high / hp_catchup_rsi_hi
  signal_type: { mov_rsi: 0, bollinger: 1, ma_cross: 2,
    // options_wall (3) / options_vix (4): RETIRED 2026-12-09, RECLAIMED
    // 2026-12-15 by the options -> underlying study's re-designed
    // families (options_wall = the OBSERVATIONAL strike-wall breach
    // flags, never a trade; options_vix = the vol-index panic rules)
    options_wall: 3, options_vix: 4, momentum: 5, rf_break: 6, hedge_pairs: 7, hp_rsi: 8,
    // rebound (9, 2026-10-26): the drop→rebound→resolution family —
    // the ma-spread rebound study's graduates as rule cells (the
    // PE-conditioned variant half unlinked 2026-11-01)
    rebound: 9,
    // macd (10, 2026-10-26): the classic MACD crossover family — the
    // typical-EMA study's product (classic 12/26/9 spans; ema12/ema26
    // precomputed in tech_stats since the same day)
    macd: 10,
    // crowdedness (11, 2026-11-16): the market crowdedness composite
    // (analysis.market_crowdedness) as rule cells on the index itself —
    // BUY below the pool's own bottom crowding tail (washout
    // reversion), SELL above the top tail (exit timing)
    crowdedness: 11,
    // volatility (12, 2026-11-18): the realized-volatility panel
    // (analysis.volatility) as rule cells — the leverage-effect tails:
    // spike BUY a vol axis above its own trailing top-q adaptive tail
    // with price below its 5-rows-ago close (vol peaks cluster at
    // price troughs); crush SELL below its bottom tail at the
    // trailing-high stretch (complacency at the top, exit timing)
    volatility: 12,
    // news_wash (13) RETIRED 2026-11-22: the family was deleted;
    // code 13 stays reserved
    // debt_rf (14, 2026-12-03): ChinaBond yield-curve Roof/Floor
    // Trendlines rules (yield high = BUY, yield low = SELL)
    debt_rf: 14,
    // the MONEY-FLOW families (15-18, 2026-12-07): the four
    // volume-weighted indicators the ma-spread pipeline materializes in
    // analysis.mov_ave_money_flow, each its own signal type so the
    // Short-Term Movs pick strip can disable the ones a security's
    // source cannot compute (no turnover -> all four; close + turnover
    // only -> cmf and ad, which need the day's published high/low)
    vwap: 15,
    mfi: 16,
    cmf: 17,
    ad: 18,
    // seesaw (19, 2026-12-07): the Stock-Bond See-Saw (股债跷跷板)
    // family — the flight-to-quality wash as standalone cells: the
    // index in its own RSI bottom-tail capitulation while the code's
    // OWN see-saw gauge (the rolling corr of its daily return with
    // the 10Y CGB yield change) is ON. ALL-BUY; index-only universe.
    // The reverse direction (equity -> bond) lives in the debt scope
    // of Short-Term Movs (analysis.debt_seesaw_signal)
    seesaw: 19,
    // custom (20, 2026-12-10 as 'simple', renamed 2026-12-12): the CUSTOM rules tier — a lightweight
    // signal family with its OWN table pair (analysis_signals
    // custom_rules + custom_signals), fired AS DEFINED (no
    // trend/regime cells, no measured gate — evidence informational).
    // NOT in the SIGNAL_FAMILY_ENTRIES registry: its own module
    // analysis.analysis_signals.custom, its own page
    // /analysis/signals/custom. First rule: open_close_gap
    custom: 20,
  },
  // the family config grid (converted 2026-10-11): SERIES codes
  // (curves) 0.., THRESHOLD codes (thresholds/history)
  // (series + 1) * 100 + width ordinal; the SINGLE-WIDTH retest
  // kinds use their series code for BOTH roles (label_dim is
  // UNIQUE(domain, label) — one label, one code; join: code < 100
  // ? code : code / 100 - 1)
  signal_sub_type: {
    rsi3: 0,
    rsi6: 1,
    rsi10: 2,
    rsi14: 3,
    rsi20: 4,
    rsi60: 5,
    boll5: 6,
    boll20: 7,
    boll60: 8,
    ma20_cross: 9,
    ma60_cross: 10,
    ma20_retest: 11,
    ma60_retest: 12,
    ma120_deep: 13,
    ma252_deep: 14,
    ma20_ecross: 15,
    ma60_ecross: 16,
    ma20_eretest: 17,
    ma60_eretest: 18,
    ma120_edeep: 19,
    ma252_edeep: 20,
    ma20_gap: 21,
    ma60_gap: 22,
    ma120_gap: 23,
    ma252_gap: 24,
    ma20_egap: 25,
    ma60_egap: 26,
    ma120_egap: 27,
    ma252_egap: 28,
    rsi3_1pct: 100,
    rsi3_2pct: 101,
    rsi3_3pct: 102,
    rsi6_1pct: 200,
    rsi6_2pct: 201,
    rsi6_3pct: 202,
    rsi6_5pct: 204,
    rsi6_10pct: 209,
    rsi10_1pct: 300,
    rsi10_2pct: 301,
    rsi10_3pct: 302,
    rsi10_5pct: 304,
    rsi10_10pct: 309,
    // the Wilder failure-swing pattern subs (2026-11-19, the RSI canon
    // study's graduate): just past the tail-ordinal decade, within the
    // window's century block
    rsi10_fswing: 310,
    rsi14_1pct: 400,
    rsi14_2pct: 401,
    rsi14_3pct: 402,
    rsi14_5pct: 404,
    rsi14_10pct: 409,
    rsi14_fswing: 410,
    rsi20_1pct: 500,
    rsi20_2pct: 501,
    rsi20_3pct: 502,
    rsi60_1pct: 600,
    rsi60_2pct: 601,
    rsi60_3pct: 602,
    boll5_2std: 700,
    boll5_2p5std: 701,
    boll5_3std: 702,
    boll20_2std: 800,
    boll20_2p5std: 801,
    boll20_3std: 802,
    boll60_2std: 900,
    boll60_2p5std: 901,
    boll60_3std: 902,
    ma20_s11: 1000,
    ma20_s21: 1001,
    ma20_s42: 1002,
    ma60_s11: 1100,
    ma60_s21: 1101,
    ma60_s42: 1102,
    ma120_d8pct: 1400,
    ma120_d12pct: 1401,
    ma252_d8pct: 1500,
    ma252_d12pct: 1501,
    ma20_es11: 1600,
    ma20_es21: 1601,
    ma20_es42: 1602,
    ma60_es11: 1700,
    ma60_es21: 1701,
    ma60_es42: 1702,
    ma20_x1pct: 3000,
    ma20_x2pct: 3001,
    ma20_x3pct: 3002,
    ma60_x1pct: 3100,
    ma60_x2pct: 3101,
    ma60_x3pct: 3102,
    ma20_ex1pct: 3200,
    ma20_ex2pct: 3201,
    ma20_ex3pct: 3202,
    ma60_ex1pct: 3300,
    ma60_ex2pct: 3301,
    ma60_ex3pct: 3302,
    ma120_ed8pct: 2000,
    ma120_ed12pct: 2001,
    ma252_ed8pct: 2100,
    ma20_g3pct: 2200,
    ma20_g5pct: 2201,
    ma20_g8pct: 2202,
    ma60_g3pct: 2300,
    ma60_g5pct: 2301,
    ma60_g8pct: 2302,
    ma120_g3pct: 2400,
    ma120_g5pct: 2401,
    ma120_g8pct: 2402,
    ma252_g3pct: 2500,
    ma252_g5pct: 2501,
    ma252_g8pct: 2502,
    ma20_eg3pct: 2600,
    ma20_eg5pct: 2601,
    ma20_eg8pct: 2602,
    ma60_eg3pct: 2700,
    ma60_eg5pct: 2701,
    ma60_eg8pct: 2702,
    ma120_eg3pct: 2800,
    ma120_eg5pct: 2801,
    ma120_eg8pct: 2802,
    ma252_eg3pct: 2900,
    ma252_eg5pct: 2901,
    ma252_eg8pct: 2902,
    // ow_* / ovix_* (2026-10-12..19) RETIRED 2026-12-09 with the
    // options signal families (codes stay reserved; the RECLAIMED
    // type codes 3/4 use the NEW blocks 6700+ / 6800+ below)
    ma252_ed12pct: 2101,
    // momentum (2026-10-15): the log-return momentum family — mom5 /
    // mom20 the FIXED 5/20d anchor SERIES, momshort / mommid / momlong
    // the VOL-ADAPTIVE lookback SERIES of analysis.mov_ave_momentum
    // (thresholds only, no curves): the nested 1/2/3% tail carve of
    // the axis's own trailing-5y log-return ln(1+momentum) quantile
    mom5: 50,
    mom20: 51,
    momshort: 52,
    mommid: 53,
    momlong: 54,
    mom5_1pct: 5100,
    mom5_2pct: 5101,
    mom5_3pct: 5102,
    mom20_1pct: 5200,
    mom20_2pct: 5201,
    mom20_3pct: 5202,
    momshort_1pct: 5300,
    momshort_2pct: 5301,
    momshort_3pct: 5302,
    mommid_1pct: 5400,
    mommid_2pct: 5401,
    mommid_3pct: 5402,
    momlong_1pct: 5500,
    momlong_2pct: 5501,
    momlong_3pct: 5502,
    // rf_break (2026-10-16): the roof/floor breakout family — the
    // close beyond the PRIOR day's roof/floor level per window x
    // method. RETIRED 2026-10-26 (the legacy cleanup): the catch-all
    // roof-buy / floor-sell entries 5600-5633 are decode-only
    // vocabulary — the family trades the deep tiers + floor bounce,
    // ALL-BUY. Plain = donchian (window extremes), _med_ = the
    // median consensus of the five estimate methods
    rf60_roof: 5600,
    rf120_roof: 5601,
    rf252_roof: 5602,
    rf504_roof: 5603,
    rf60_floor: 5610,
    rf120_floor: 5611,
    rf252_floor: 5612,
    rf504_floor: 5613,
    rf60_med_roof: 5620,
    rf120_med_roof: 5621,
    rf252_med_roof: 5622,
    rf504_med_roof: 5623,
    rf60_med_floor: 5630,
    rf120_med_floor: 5631,
    rf252_med_floor: 5632,
    rf504_med_floor: 5633,
    // rf_break deep tiers (2026-10-26, the depth-split study's
    // graduates): roof_deep BUY (depth-gated continuation beyond the
    // prior day's roof) and floor_deep BUY (the capitulation V-bottom
    // below the prior day's floor) — bars self-adaptive per cell
    rf60_roof_deep: 5640,
    rf120_roof_deep: 5641,
    rf252_roof_deep: 5642,
    rf504_roof_deep: 5643,
    rf60_floor_deep: 5650,
    rf120_floor_deep: 5651,
    rf252_floor_deep: 5652,
    rf504_floor_deep: 5653,
    rf60_med_roof_deep: 5660,
    rf120_med_roof_deep: 5661,
    rf252_med_roof_deep: 5662,
    rf504_med_roof_deep: 5663,
    rf60_med_floor_deep: 5670,
    rf120_med_floor_deep: 5671,
    rf252_med_floor_deep: 5672,
    rf504_med_floor_deep: 5673,
    // rf_break floor bounce (2026-10-26, the two-method gap study's
    // graduate): the close breaks the prior day's MEDIAN consensus
    // floor while the DONCHIAN wick floor still holds — the
    // consensus-broken / wick-intact bounce BUY (cross-method, one
    // population per window; t 3.0-4.5 at all four windows)
    rf60_floor_bounce: 5680,
    rf120_floor_bounce: 5681,
    rf252_floor_bounce: 5682,
    rf504_floor_bounce: 5683,
    // ma_cross breadth additions (2026-10-16): the market-level
    // breadth rules — the Zweig thrust (BUY) + the 9:1 up/down days
    ma_breadth_thrust: 5700,
    ma_9to1_up: 5701,
    ma_9to1_dn: 5702,
    // hedge_pairs (2026-10-18, block 5800+): the discoveries of the
    // long–long anti-correlated pair study — entry = broad-market
    // drawdown gate x both legs' sigma-depth; harvest = the staged
    // volatility-harvest exits on the pair ratio z (sell the
    // relatively-high leg, then the laggard at its own high); stops
    // = the beta stop + the hedge-regime break; regime_flip = the
    // observational hedgeable turn-on
    hp_entry_dd5_z1: 5800,
    hp_entry_dd5_z2: 5801,
    hp_entry_dd10_z1: 5802,
    hp_entry_dd10_z2: 5803,
    hp_harvest_z15: 5804,
    hp_harvest_z20: 5805,
    hp_catchup_z1: 5806,
    hp_catchup_z2: 5807,
    hp_stop_mkt_dd20: 5808,
    hp_stop_mkt_dd30: 5809,
    hp_stop_regime: 5810,
    hp_regime_flip: 5811,
    // the 2026-10-18 market-decoupling rework: both legs' own
    // Short-Term-Movs RSI tail signals paired within ~5 days (entry),
    // the laggard's own RSI high-tail (catch-up) — the market-drawdown
    // entries / MA20-z catch-ups / beta stops above are RETIRED
    hp_entry_legs_rsi: 5812,
    hp_catchup_rsi_hi: 5813,
    hp_exit_mkt_high: 5814,
    // the 2026-10-19 more-triggers graduates: the rf washout entries
    // (both legs' Donchian-floor witnesses within 5d; the _mkt twin
    // adds the market's RSI 3pct capitulation witness), the deep
    // hedgeable turn-on (offset rho <= -0.50), and the catch-up entry
    // (the weak leg re-crossing its own MA60); the per-window trio
    // 5815-5817 is RETIRED (2026-10-21 dedup — the window is a
    // run_cells candidate, not an identity)
    hp_entry_wash60: 5815,
    hp_entry_wash120: 5816,
    hp_entry_wash252: 5817,
    hp_entry_wash120_mkt: 5818,
    hp_entry_rho50: 5819,
    hp_entry_catchup_reclaim60: 5820,
    // the 2026-10-20 spread-rotation study's momentum tilt: the
    // harvest's opposite pair — hp_mom_strong BUYs the strong leg,
    // hp_mom_lag SELLs the laggard (the k grid {1.5, 2.0, 2.5} is
    // the run_cells candidate set)
    hp_mom_strong: 5821,
    hp_mom_lag: 5822,
    // the 2026-10-21 dedup's merged harvest (the z15/z20 pair's one
    // most-semantic survivor — the |ratio z| bar is a run_cells
    // candidate in bar_def.ratio_z); hp_regime_flip (5811) retired —
    // hp_entry_rho50 is the hedgeable turn-on's one record
    hp_harvest: 5823,
    // the 2026-10-21 dedup's merged washout entry (the per-window
    // trio's one most-semantic survivor — the W window is a
    // run_cells candidate in bar_def.window)
    hp_entry_wash: 5824,
    // the 2026-10-23 more-triggers graduates II (docs/
    // portfolio_more_triggers_study_2026-10-23.md): the coordination
    // widening subs — every member a sourced cell on >= 2 codes:
    // hp_entry_rsi_legs = both legs' RSI capitulation, market-free;
    // hp_entry_wash_rsi = one leg's floor breakdown + the other leg's
    // RSI-3pct witness; hp_entry_wash_mkt1 = one leg's floor
    // breakdown + the market's RSI-3pct witness. The coordinated
    // SELL side measured OUT (tops continue).
    hp_entry_rsi_legs: 5825,
    hp_entry_wash_rsi: 5826,
    hp_entry_wash_mkt1: 5827,
    // the fresh typical-solution trio (2026-10-24, user-directed):
    // hp_entry_trio = all three curves (both offset-opposite legs +
    // the broad market 000300) in their own RSI capitulation tails the
    // same day — the co-wash BUY of the inverse-vol long-long pair,
    // the ONE shipped sub type; hp_exit_trio = the blow-off mirror,
    // the engine's MEASURED asymmetry check (thin — tops continue;
    // rows discarded, registered for decode only)
    hp_entry_trio: 5828,
    hp_exit_trio: 5829,
    // the simplified portfolio's per-curve witness record — payload
    // vocabulary only, no rule rows carry it. 2026-10-25: the per-ROLE
    // labels supersede 5830 for new rows (market / leg A / leg B each
    // their own sub type); 5830 stays for old-history decode
    hp_rsi_witness: 5830,
    hp_rsi_witness_mkt: 5831,
    hp_rsi_witness_leg_a: 5832,
    hp_rsi_witness_leg_b: 5833,
    // the SPREAD one-buy-one-sell sub (2026-10-25, user-directed "one
    // buy one sell by the spread between two negative corr curves,
    // disregarding the benchmark curve"): hp_entry_spread = the pair's
    // long-short SPREAD curve (w_a*r_a - w_b*r_b compounded, the
    // fetch's own lagged inverse-vol weights, NO market curve) in its
    // own Wilder-RSI(14/10) bottom tail vs its own adaptive percentile
    // bar — the classic pairs CONVERGENCE trade: BUY the laggard leg
    // A, SELL the leader leg B (response = the spread value's forward
    // blend). hp_exit_spread = the TOP-TAIL EXIT, shipped 2026-10-25
    // evening (the spread at its RSI exhaustion tail: SELL the leader
    // leg A / BUY the laggard leg B — exit timing, never pooled-gated);
    // hp_spread_buy_leg / hp_spread_sell_leg = the event's per-ROLE
    // witness records (payload vocabulary, no rule rows behind them)
    hp_entry_spread: 5834,
    hp_spread_buy_leg: 5835,
    hp_spread_sell_leg: 5836,
    hp_exit_spread: 5837,
    // the DEBT mode (2026-11-29; the two-leg rule the same day,
    // user-directed "refactor the rule that there should be two legs"):
    // hp_debt_wash = a broad-market index in its own RSI capitulation
    // tail while its ChinaBond yield leg is RALLYING (the yield at or
    // below kσ under its trailing 20-row mean — the bond-native trend
    // gauge; no market curve); the index bought with the yield leg as
    // the hedge. hp_debt_witness_yield = the yield leg's WITNESS record
    // on a debt event (payload vocabulary, no rule rows)
    // (since 2026-11-30 the wash fires only under the yield-LEVEL
    // veto — the yield more than 10 → 5bp above its trailing-year
    // low — and the SEE-SAW ON; hp_debt_yield_high = BUY the bond as
    // the yield turns back below its trailing-year band high after its
    // HIGH streak; hp_debt_witness_level = that turn's yield-leg
    // witness record)
    hp_debt_wash: 5838,
    hp_debt_witness_yield: 5839,
    hp_debt_yield_high: 5840,
    hp_debt_witness_level: 5841,
    // hp_debt_blowoff (2026-12-02, the both-directions rule): the DEBT
    // mode's blow-off MIRROR of the wash — SELL the index at its RSI
    // blow-off TOP tail under the yield-SPIKE anchor (a selloff rung or
    // the recently-low level-RSI entry), the bond leg BOUGHT by the
    // same recent-high determination
    hp_debt_blowoff: 5842,
    // the REBOUND family (block 5900+, 2026-10-26): the
    // drop→rebound→resolution sub types per anchor window —
    // capit = the capitulation trough-break BUY, fail = the failed
    // reclaim SELL (the stall at 0.90–1.0 recovery), reclaim = the
    // full-reclaim continuation BUY
    rebound_capit_60: 5900,
    rebound_capit_252: 5901,
    rebound_fail_60: 5902,
    rebound_fail_252: 5903,
    rebound_reclaim_60: 5904,
    rebound_reclaim_252: 5905,
    // the MACD family (block 6000+, 2026-10-26): the classic
    // signal-line crossover sub types over the classic 12/26/9 spans —
    // macd_cross_up BUY (the momentum turn) / macd_cross_dn SELL
    // (exit timing)
    macd_cross_up: 6000,
    macd_cross_dn: 6001,
    // the CROWDEDNESS family (block 6120+, 2026-11-16 — the v3
    // recent-extreme inventory; the v2 long-percentile tail block
    // 6100-6111 retired the same day): {hot set}_{axis}_{state} over
    // the two hot-set bases x the two score axes x the two states —
    // roll_* the daily-rolling hot set, year_* the this-year pinned
    // hot set; _drain BUY = the crowd at its 60-row low while the
    // index rose, _pilein SELL = the crowd at its 60-row high while
    // the index fell (distribution churn in a decline)
    crowd_roll_score_drain: 6120,
    crowd_roll_score_pilein: 6121,
    crowd_roll_ma5_drain: 6122,
    crowd_roll_ma5_pilein: 6123,
    crowd_year_score_drain: 6124,
    crowd_year_score_pilein: 6125,
    crowd_year_ma5_drain: 6126,
    crowd_year_ma5_pilein: 6127,
    // v4 additions (2026-11-16, the user-named turning dates): drain_floor
    // BUY the crowd at its trailing-year bottom while the index ticks up;
    // tech_washout BUY the hot set under water (the capitulation catch);
    // tech_euphoria / _div SELL the blow-off stretch (+ the divergence)
    crowd_roll_score_drain_floor: 6128,
    crowd_year_score_drain_floor: 6129,
    crowd_tech_washout: 6130,
    crowd_tech_euphoria: 6131,
    crowd_tech_euphoria_div: 6132,
    // the VOLATILITY family (2026-11-18): the (axis × nested tail pct)
    // grid of the realized-vol leverage-effect family, both actions per
    // sub type — spike BUY (vol above its own adaptive top tail + the
    // price fear leg) / crush SELL (vol below its bottom tail at the
    // trailing-high stretch — exit timing). hv20 = the 20-row
    // close-to-close realized vol, ewma = the RiskMetrics fast vol
    // (λ=0.94). The FIRST grid (6200-6205, all-history 2520d
    // top-{1,2,3}% tails) retired the same day it shipped — degenerate
    // on the panel's ~7y history; decode-only now. The LOCAL grid
    // (6210+) trades the trailing-252d quantiles {5,10,15,20}%
    hv20_1pct: 6200,
    hv20_2pct: 6201,
    hv20_3pct: 6202,
    ewma_1pct: 6203,
    ewma_2pct: 6204,
    ewma_3pct: 6205,
    hv20_5pct: 6210,
    hv20_10pct: 6211,
    hv20_15pct: 6212,
    hv20_20pct: 6213,
    ewma_5pct: 6214,
    ewma_10pct: 6215,
    ewma_15pct: 6216,
    ewma_20pct: 6217,
    // the nw_* block 6220-6235 RETIRED 2026-11-22: the news_wash
    // family was deleted; the block stays reserved
    // debt_rf (2026-12-03, block 6300+): ChinaBond yield-curve
    // Roof/Floor Trendlines signal sub-types
    debt_rf_reject: 6300,
    debt_rf_touch: 6301,
    debt_rf_trendline_reject: 6302,
    // the MONEY-FLOW families (2026-12-07, block 6400+; value source
    // analysis.mov_ave_money_flow): vwap 6400-6404 (the rolling /
    // month-anchored VWAP crosses, the sigma-band stretch, the bounce
    // and the reject), mfi 6410-6422 (the tail grid, the failure
    // swing, the divergence), cmf 6430-6431 (the buffered cross, the
    // divergence), ad 6440-6442 (the A/D divergence, the Chaikin
    // oscillator cross, the trend mismatch)
    vwap20_cross: 6400,
    vwapmo_cross: 6401,
    vwap20_stretch: 6402,
    vwap20_bounce: 6403,
    vwap20_reject: 6404,
    mfi14_1pct: 6410,
    mfi14_2pct: 6411,
    mfi14_3pct: 6412,
    mfi14_5pct: 6413,
    mfi10_1pct: 6414,
    mfi10_2pct: 6415,
    mfi10_3pct: 6416,
    mfi10_5pct: 6417,
    mfi14_fswing: 6420,
    mfi10_fswing: 6421,
    mfi14_div: 6422,
    cmf20_cross: 6430,
    cmf20_div: 6431,
    ad_div: 6440,
    ad_osc_cross: 6441,
    ad_mismatch: 6442,
    // seesaw 6500-6507 (2026-12-07): ss{w}_{p}pct = the RSI(w)
    // bottom-p% wash under the see-saw gauge gate — w in {10, 14},
    // p in {1, 2, 3, 5}
    ss10_1pct: 6500,
    ss10_2pct: 6501,
    ss10_3pct: 6502,
    ss10_5pct: 6503,
    ss14_1pct: 6504,
    ss14_2pct: 6505,
    ss14_3pct: 6506,
    ss14_5pct: 6507,
    // custom 6600+ (2026-12-10): the CUSTOM rules tier's sub types.
    // open_close_gap = the open-close-gap rule v3 — the day's GAP =
    // its move in σ units on EITHER gauge (open-to-close |close-open|
    // or close-to-close |close-prev|, each vs its own trailing
    // 255-row std, shifted 1); the day's gap READING is the larger.
    // BUY on a quiet day (gap < 0.6σ, both gauges) closing a
    // ≥5-traded-day stretch with ≥60% down-gap days (a DOWN move >
    // 0.6σ on either gauge) containing a displacement (≥1 day >1.25σ
    // or ≥2 days >1σ, either gauge, direction-neutral); the cutoff =
    // that most recent stretch's first day; SELL the exact mirror on
    // up-gap days (exit timing). One sub type, both sides — the
    // action column distinguishes
    open_close_gap: 6600,
    // ema6_slope_gap (2026-12-11 as ma5_slope_gap; EMA6 + rename
    // 2026-12-12, user-directed "update to EMA6, and correct naming as
    // well to EMA6, and there is existing EMA6 in analysis so do not
    // duplicate calculation"): the custom tier's second rule — the
    // narrow-gap fade of a consistent EMA6 trend stretch. The PREV
    // stretch (>= 5 consecutive traded days, ending the day BEFORE the
    // trigger) of CONSISTENT EMA6 slope sign (EMA6 = the PRECOMPUTED
    // stats.*_tech_stats.ema6 — span 6, the recursive EMA whose recent
    // days carry exponentially heavier weight, read never recomputed;
    // was an SMA5 at the first build, an in-engine EMA5 for one day;
    // slope = EMA6 vs its prior-row value — every daily slope the same
    // sign); the trigger day's gap reading (the SAME shared gauge the
    // open_close_gap rule reads — the larger of open-to-close and
    // close-to-close, each vs its own trailing 255-row std, shifted 1)
    // is NARROW: < 0.4σ, both gauges quiet. slope > 0 (a rising-EMA6
    // stretch) → SELL (exit timing); slope < 0 (a falling-EMA6
    // stretch) → BUY (reversal). One fire per stretch episode (the
    // first narrow-gap day inside each consecutive qualifying run);
    // the cutoff = the stretch's first day. One sub type, both sides.
    ema6_slope_gap: 6601,
    // ema6_slope_deacceleration (2026-12-12 as the SELL-ONLY
    // 'ema6_slope_drop'; RENAMED + given the BUY MIRROR the same day,
    // user-directed "rename EMA6 Slope Drop to EMA6 Slope
    // Deacceleration, then mirror Sell for EMA6 Slope Deacceleration
    // to implement for Buy as well"; the turn sub rule 6602
    // 'ema6_slope_turn' REMOVED the same day): the custom tier's
    // THIRD rule. The SAME shared EMA6 machinery with a different
    // TRIGGER: the PREV stretch is the last >= 2 consecutive traded
    // days whose EMA6 slope sat on ONE side of its own trailing
    // 255-row average (the mean of the PRIOR window's slopes, min 60,
    // shifted 1 — the day's own slope never enters its own average) —
    // all HIGHER (an above-average climb, the sell side) or all LOWER
    // (a below-average decline, the buy side), ending the day BEFORE
    // the trigger; the day's gap reading (the SAME shared gauge the
    // open_close_gap rule reads — the larger of open-to-close and
    // close-to-close, each vs its own trailing 255-row std, shifted
    // 1) is BIG: > 1.0σ (EMA6_DEACC_GAP_BAR — the rule fires BEYOND
    // the bar, unlike the two gap rules' quiet/narrow fires under
    // theirs), AND the day is a REAL DEACCELERATION of its stretch's
    // side: the curvature (the slope's own one-row change) turned
    // AGAINST it beyond a 0.002%-of-close noise floor — NEGATIVE on
    // the above-average climb (the rollover → SELL, exit timing),
    // POSITIVE on the below-average decline (the fall deaccelerating
    // → BUY, reversal). Every qualifying day fires; the recorded
    // signal is the trigger day's gap in σ units vs reference 1.0
    // (excess POSITIVE).
    ema6_slope_deacceleration: 6603,
    // no_jump (2026-12-13, user-directed "add a new family no jump, that
    // is no action of sell nor buy if close to close has a large gap"):
    // the custom tier's FOURTH rule and its first NO-ACTION rule — the
    // day's close-to-close gap vs its own trailing 2y std (the CLOSE
    // gauge alone) beyond 4.5σ, the bar the 2-year audit set (the next
    // jump day within 5 traded rows 33..47% of the time vs 6..9%). Every
    // jump day fires BOTH sides at a fixed NEGATIVE confidence (-150bp):
    // NO BUY and NO SELL, never the inverse action; direction-neutral.
    no_jump: 6604,
    // no-action 6605..6609 (2026-12-13, user-directed "study and add
    // history 5d or more day ema ... and ohlc and close to close gap as
    // prior knowledge to make no action decision ... increase more
    // actions ... implement as sub signal rules"): the custom tier's
    // ONE-SIDED no-action rules — the prior knowledge on a jump day
    // (the earlier days' EMA6 move over the prior 5 rows, the day's
    // turnover vs its own prior-252-row mean, the ETF breadth) decides
    // the side; each fires its ONE declined side at the fixed NEGATIVE
    // confidence (-150bp) where that action measured a loss and leaves
    // the other side free (no_jump keeps the direction-neutral
    // remainder). no_capitulation_sell: NO SELL on the DOWN jump that
    // reverts; no_breakout_sell: NO SELL on the UP jump that continues;
    // no_climax_buy: NO BUY on an index up jump on a volume climax (>=
    // 3x); no_lone_jump_buy: NO BUY on an ETF jump the market did not
    // join (< 5% of the universe); no_panic_sell: NO SELL on an ETF
    // NON-jump day >= 3% below its EMA6.
    no_capitulation_sell: 6605,
    no_breakout_sell: 6606,
    no_climax_buy: 6607,
    no_lone_jump_buy: 6608,
    no_panic_sell: 6609,
    // conflict no-action 6610..6611 (2026-12-16, user-directed "study
    // more to populate more no action; ok to add compounding to study
    // signal combination"): the custom tier's CONFLICT no-action rules —
    // the COMPOUNDING CANCEL lens as a mark. On a day a POSITIVE custom
    // rule fired, an OPPOSITE-side REGULAR-family signal
    // (analysis_signals.history_signals, confidence >= 0) fired the
    // SAME day on the same security; each blocks the action the custom
    // rule fired at the fixed NEGATIVE confidence (-150bp) — the marked
    // cohorts fail their own side's gate everywhere, the kept
    // populations measure positive. no_conflict_buy: NO BUY on a custom
    // BUY fire the day a regular SELL signal fired (a top-tail day —
    // the rebound is already gone); no_conflict_sell: NO SELL on a
    // custom SELL fire the day a regular BUY signal fired (a washout
    // day — the exit's top is behind it).
    no_conflict_buy: 6610,
    no_conflict_sell: 6611,
    // options_vix 6700+ (2026-12-15, the options -> underlying study):
    // the vol-index panic rules on the UNDERLYING. ovix_atr_vol (BUY):
    // the day move <= -2 x ATR20 WITH a vol response (5-session vol
    // change > +10%); ovix_spike (BUY): 5-session vol change >= +20%
    // gated by realized vol elevated; ovix_zlo (SELL, exit timing):
    // vol_z_20 < -2 (the vol collapse); ovix_panic_peak (BUY): the vol
    // index above its prior 120-session max x 1.05, vol change > +10%,
    // close below its 5-sessions-ago close
    ovix_atr_vol: 6700,
    ovix_spike: 6701,
    ovix_zlo: 6702,
    ovix_panic_peak: 6703,
    // ovix_euphoria_peak 6704 (2026-12-16): the peak's SELL flag —
    // new 120d vol high + vol response + the close ABOVE its
    // 5-sessions-ago level; OBSERVATIONAL wait rows + a sell-side
    // window partner of the compounding pass (never a bearer)
    // options_wall 6800+ (the same study): the strike-wall breaches —
    // the close crossing the largest near-term open-interest strike —
    // as OBSERVATIONAL wait rows (no wall event clears the bar; the
    // family records the context flags and never trades).
    // 6802+ (2026-12-17 rule-design study, trading promotion
    // user-approved): ow_exit_flush_low is the corridor EXIT_LOW ×
    // FLUSH capitulation snap-back — the family's one TRADING sub;
    // ow_exit_noise_low (the NOISE continuation flag), ow_put_reclaim
    // / ow_call_relose (the breach lifecycle completed) stay wait rows
    ow_put_breach: 6800,
    ow_call_breach: 6801,
    ow_exit_flush_low: 6802,
    ow_exit_noise_low: 6803,
    ow_put_reclaim: 6804,
    ow_call_relose: 6805,
    // no-action 7000+ (2026-12-13, user-directed): the INVALIDATION
    // rules of engines/no_action as their OWN signal_sub_type under
    // the family they invalidate. Code = 7000 + the retired
    // no_action_reason code (the overlay table's reason vocabulary —
    // analysis_signals.no_action_signals retired with the migration);
    // only the ACTIVE rules carry codes; the declined buy/sell side
    // rides the row's action + the NEGATIVE confidence (the ✕-crossed
    // NO BUY / NO SELL conventions). 7019 reserved for the
    // implemented-but-inactive ma_orderly_bounce_buy.
    rf_squeeze_break: 7007,
    rsi_squeeze_buy: 7008,
    mom_squeeze_buy: 7009,
    rebound_squeeze_buy: 7010,
    crowd_squeeze_buy: 7011,
    rsi_quiet_sell: 7012,
    boll_quiet_sell: 7013,
    ma_quiet_sell: 7014,
    macd_quiet_sell: 7015,
    macd_tiny_cross: 7016,
    rsi_chop_sell: 7017,
    rebound_volcontr_buy: 7018,
    rf_floor_quiet_buy: 7020,
    mom_lone_buy: 7021,
    mom_lone_sell: 7022,
    rsi_lone_buy: 7023,
    crowd_lone_sell: 7024,
    ma_thin_turnover_buy: 7025,
    macd_panic_sell: 7026,
    crowd_lone_washout_buy: 7027,
    crowd_quiet_sell: 7028,
  },
  weighting: { equal: 0, amt: 1 },
  rank_side: { HYPE: 0, DRAIN: 1 },
  pool_size: { small: 0, mid: 1, large: 2, all: 3 },
  // aggregation_src: which member universe a stats.industry_basic_stats
  // row aggregates (2026-12-18). Code order is semantic
  // index -> etf -> stock -> all (union code last, like pool_size);
  // 3 = the blended composite every composite-column consumer reads.
  // Margin Trends' category all/etf/stock = codes 3/1/2.
  aggregation_src: { index: 0, etf: 1, stock: 2, all: 3 },
  // stock_change_bucket: daily pct-change distribution bucket of
  // analysis.industry_stock_change_dist (Stock Attribution audit). Bucket
  // k = [edge[k-1], edge[k]) over edges -17.5/-12.5/-7.5/-5/-2.5/0/2.5/
  // 5/7.5/12.5/17.5 (%); code order is semantic (drop tail -> rise tail)
  // and doubles as the presentation order; pct_change == 0 falls in
  // bucket 6 ('0~2.5%').
  stock_change_bucket: {
    '<-17.5%': 0,
    '-17.5~-12.5%': 1,
    '-12.5~-7.5%': 2,
    '-7.5~-5%': 3,
    '-5~-2.5%': 4,
    '-2.5~0%': 5,
    '0~2.5%': 6,
    '2.5~5%': 7,
    '5~7.5%': 8,
    '7.5~12.5%': 9,
    '12.5~17.5%': 10,
    '>=17.5%': 11,
  },
  px_speed: { sharp_dn: 0, slow_dn: 1, flat: 2, slow_up: 3, sharp_up: 4 },
  vol_state: { shrink: 0, normal: 1, heavy: 2 },
  spread_verdict: { stretched_low: 0, neutral: 1, stretched_high: 2 },
  ma_alignment: { bearish: 0, mixed: 1, bullish: 2 },
  // analysis.mov_ave_money_flow.input_mode — WHICH of the OHLCV inputs
  // the daily bar's source carries (2026-12-07; the Short-Term Movs
  // pick strip disables the money-flow indicators a security cannot
  // compute). Most complete first: high/low count only when real (not
  // the synthesized is_ohl_estimated rows), volume = the house
  // trading_amount when > 0.
  ohlcv_input: { ohlcv: 0, close_volume: 1, ohlc_only: 2, close_only: 3 },
  // analysis.valuation / valuation_rules / valuation_performance
  // (valuation_type) — the VALUATION TYPE of the Signals Valuation page
  // (its type pick; 2026-12-06): pe = raw PE (equity scopes);
  // spread_treasury = credit minus same-tenor treasury (bp, no cgb);
  // spread_policy = yield minus the OMO policy step (bp); pe_ratio =
  // the PE ratio vs the SSE Composite benchmark (equity scopes,
  // analysis.pe_ratio imported verbatim — 2026-12-07);
  // equity_bond_premium = the equity-bond premium 股债性价比, the earnings
  // yield 100/PE minus the 10Y CGB yield in bp, HIGH = equities cheap
  // vs bonds (equity scopes — 2026-12-07); bond_equity_premium = the
  // reverse premium 债股性价比, the series' raw yield minus the SSE
  // Composite's earnings yield in bp, HIGH = the bond cheap vs equities
  // (debt scope — 2026-12-07).
  valuation_type: {
    pe: 0,
    spread_treasury: 1,
    spread_policy: 2,
    pe_ratio: 3,
    equity_bond_premium: 4,
    bond_equity_premium: 5,
  },
  // analysis.valuation_rules / valuation_performance (valuation_sub_type)
  // — the VALUATION SUB TYPE: WHICH RULE under the valuation type (one
  // rule = one valuation curve; 2026-12-06): level = the type's raw level
  // curve, no parameter.
  valuation_sub_type: { level: 0 },
  // analysis.valuation_performance (horizon) — the FORECAST HORIZON of
  // the valuation evaluation: over how many rows after an entry the
  // forward high / low are measured (252 / 504 / 756 / 1260 rows =
  // 1y / 2y / 3y / 5y; 2026-12-06).
  valuation_horizon: { '1y': 0, '2y': 1, '3y': 2, '5y': 3 },
  // analysis.valuation_performance (side) — the VALUATION SIDE of the
  // entries a snapshot measures (valuation does not trigger buy/sell —
  // a rule's reading carries sides): cheap = the outer zone of the
  // own-history rank at the rule's cheap end (PE low, a spread HIGH),
  // expensive = the outer zone at the other end (2026-12-06).
  valuation_side: { cheap: 0, expensive: 1 },
  // analysis.valuation_performance (target) — WHICH CURVE a snapshot
  // measures the forward high / low on: curve = the rule's own
  // valuation curve (the PE level, a spread level), underlying = the
  // security's UNDERLYING movement curve, no benchmark (the price chain
  // / composite level on equity, the raw yield on debt — never the PE
  // itself, never the spread offset re-applied) (2026-12-07).
  valuation_target: { curve: 0, underlying: 1 },
  // analysis_signals.risk / risk_rules / risk_performance (risk_type) —
  // the RISK TYPE of the Signals Risks page (the Valuation page's
  // structural twin; 2026-12-08): WHICH risk measure the curve / the
  // rule reads. margin = the MARGIN (融资) LEVERAGE RISK — the margin
  // financing balance 融资余额 (the stock of leveraged longs) imported
  // verbatim from the margins analytics, in yuan; roof_floor_gap
  // (2026-12-12) = the Roof/Floor Gaps family, imported from the
  // MA-Spread page's Roof/Floor Gaps read (the close's position inside
  // its trailing 252-session roof/floor close range, the two gap lines
  // folded) — the etf / index / stock scopes.
  risk_type: { margin: 0, roof_floor_gap: 1, trend: 2 },
  // analysis_signals.risk / risk_rules / risk_performance
  // (risk_sub_type) — the RISK SUB TYPE: WHICH RULE under the risk
  // type, and (2026-12-12, user-directed "under the Roof/Floor Gaps
  // implement another sub type for slope, keep the current range
  // position") a PK member of analysis_signals.risk — the curve grain
  // IS the rule grain, one curve + own-history rank per sub type:
  // balance = the margin type's raw balance-level curve, no parameter;
  // range_position_60d / range_position_120d / range_position_252d /
  // range_position_504d = the roof_floor_gap type's close-in-range
  // position curves, one per day range (2026-12-13, user-directed
  // "for Roof/Floor Gaps · range position, also split to 60d, 120d,
  // 252d and 504d to map Roof/Floor Gaps · slope" — the single-window
  // `range_position` = code 1 retired with the split), 0 = the window
  // floor / 100 = the window roof, no parameter; slope_60d /
  // slope_120d / slope_252d / slope_504d = the roof_floor_gap type's
  // SIGNED SLOPE gauges, one per day range (2026-12-12, user-directed
  // "the since extreme should have multiple days ... diff sub type
  // rules per day range") — the pace off the active extreme of that
  // window's roof/floor range, % per session, no parameter. BOTH
  // day-range families' codes ascend by window and map 1:1: 60d /
  // 120d / 252d / 504d (2y).
  risk_sub_type: {
    balance: 0,
    // 1 exchange_mean (2026-12-17): the margin type's MARKET-WIDE MEAN
    // curve — the mean of the two venues' rz_balance totals on the
    // dates both publish, EMA6 + own-history rank, stored at the
    // exchange scope's 'MEAN' code; no rule row — the industry margin
    // charts' reference overlay (the 2nd plot) and the continuous
    // kernel's market-wide risk dim's curve.
    exchange_mean: 1,
    slope_60d: 2,
    slope_120d: 3,
    slope_252d: 4,
    slope_504d: 5,
    range_position_60d: 6,
    range_position_120d: 7,
    range_position_252d: 8,
    range_position_504d: 9,
    // 10 leg_monotone (2026-12-16, the trend type's only sub type): the
    // current rise/fall leg's Kaufman-efficiency monotonicity so far,
    // own-history rank — the continuous kernel's trending dim's curve.
    leg_monotone: 10,
  },
  // analysis_signals.risk_performance (horizon) — the FORECAST HORIZON
  // of the risk evaluation: over how many rows after an entry the
  // forward high / low are measured (252 / 504 / 756 / 1260 rows =
  // 1y / 2y / 3y / 5y).
  risk_horizon: { '1y': 0, '2y': 1, '3y': 2, '5y': 3 },
  // analysis_signals.risk_performance (side) — the RISK SIDE of the
  // entries a forecast run measures (risk does not trigger buy/sell —
  // a rule's reading carries sides; user-directed 2026-12-11 "the side
  // is only named high/low" — the generic positional pair): high = the
  // outer zone of the own-history rank at the curve's HIGH end (the
  // margin balance: the leveraged side — a heavy balance is leveraged),
  // low = the outer zone at the LOW end (the deleveraged side).
  risk_side: { high: 0, low: 1 },
  // analysis_signals.risk_performance (target) — WHICH CURVE a forecast
  // run measures the forward high / low on: curve = the rule's own risk
  // curve (the margin balance level), underlying = the security's
  // UNDERLYING movement curve, no benchmark (the price chain /
  // composite level — never the balance itself).
  risk_target: { curve: 0, underlying: 1 },
  // analysis_signals.trend_regimes_rules (trend_regime_type) — the
  // TREND REGIME TYPE of the Trends & Regimes page (2026-12-14; the tier
  // renamed from 'metadata' 2026-12-16): trend_regimes (price trend +
  // market regime) and ma_chain_alignment (five-leg MA-chain alignment).
  trend_regime_type: { trend_regimes: 0, ma_chain_alignment: 1 },
  // analysis_signals.trend_regimes_rules (trend_regime_sub_type) — WHICH
  // RULE under the trend-regime type: trend (analysis.trend_days), regime
  // (stats.market_regimes), alignment (analysis.mov_ave_spreads_detail).
  trend_regime_sub_type: { trend: 0, regime: 1, alignment: 2 },
  board: { MAIN: 0, STAR: 1, GEM: 2, BSE: 3 },
  sec_owner_type: {
    fund_manager: 0,
    broker: 1,
    asset_manager: 2,
    insurance: 3,
    bank: 4,
    company: 5,
    other: 6,
    // 7-9 extend the issuer-registry vocabulary to the HOLDER domain
    // (builds.financial_report holder lists): fund = a fund product /
    // asset-management plan as printed in a holder list, state =
    // central-state institutions (汇金/证金/财政部-style), individual =
    // natural persons.
    fund: 7,
    state: 8,
    individual: 9,
  },
  // stats.sec_holders.sub_type + stats.sec_holder_positions.sub_type —
  // the STATE-OWNED refinement selected by the parent sec_owner_type
  // (the ext_resource/ext_http_source parent-selection pattern):
  // state_<business> = a state-owned entity at that business class
  // (国有法人 nature or a central-state institution name); NULL =
  // not state-owned / unclassified. Code order mirrors the parent
  // business types.
  sec_owner_sub_type: {
    state_fund: 0,
    state_insurance: 1,
    state_bank: 2,
    state_broker: 3,
    state_fund_manager: 4,
    state_asset_manager: 5,
    state_company: 6,
  },
  // stats.sec_holder_positions.list_type — WHICH top-N holder list a
  // position row comes from (a stock report can carry both shareholder
  // lists; an ETF report carries fund_holder).
  holder_list_type: {
    shareholder_full: 0,
    shareholder_float: 1,
    fund_holder: 2,
  },
  // stats.stock_report_dividends.kind — WHICH dividend fact about a
  // distribution year a report row states.
  stock_report_dividend_kind: {
    plan: 0,
    implementation: 1,
    annual_summary: 2,
  },
  option_type: { CALL: 0, PUT: 1 },
  skew_type: {
    oi_moneyness: 0,
    iv_smile: 1,
    greek_delta: 2,
    greek_gamma: 3,
    greek_vega: 4,
  },
  contract_type: { index: 0, bond: 1 },
  // stats.macro_identity.macro_type — macro daily family's instrument
  // type (gold/silver via SGE+COMEX; nat_gas/crude_oil via sina NYMEX;
  // btc/eth via the Binance mirror). Its parent group rides asset_class.
  macro_type: { gold: 0, silver: 1, nat_gas: 2, crude_oil: 3, btc: 4, eth: 5 },
  // stats.macro_identity.asset_class — the family's asset-class group,
  // parent of macro_type: precious_metal covers gold+silver, energy
  // covers nat_gas+crude_oil, crypto covers btc+eth.
  asset_class: { precious_metal: 0, energy: 1, crypto: 2 },
  // stats.macro_classification.macro_source — which stats table backs each
  // classified macro series (0 global macro daily, 1 US indices/DXY,
  // 2 UST curve, 3 US overnight rates SOFR + IORB, 4-8 the PBoC policy
  // tables behind the CN macro series of stats.v_cn_macro_series, 9-13 the
  // PBoC monthly STATISTICS tables behind the same view).
  macro_source: {
    macro_daily: 0,
    us_index: 1,
    us_treasury: 2,
    us_short_rate: 3,
    debt_omo: 4,
    debt_repo: 5,
    debt_outright_repo: 6,
    debt_mlf: 7,
    debt_lpr: 8,
    pboc_afre_flow: 9,
    pboc_afre_stock: 10,
    pboc_official_reserve: 11,
    pboc_depository_corp_survey: 12,
    pboc_overseas_rmb_assets: 13,
  },
  // stats.debt_credit_curve.credit_curve — WHICH ChinaBond credit-bond  // yield curve a row prices (converted at birth 2026-11-28). Code order
  // is semantic: family order (中短期票据 mtn → 城投债 lgbv → 二级资本债
  // t2 → 同业存单 ncd), rating high → low inside a family — three iconic
  // grades per family. The label IS the downloads' curve_key.
  credit_curve: {
    mtn_aaa: 0,
    mtn_aa_plus: 1,
    mtn_aa: 2,
    lgbv_aaa: 3,
    lgbv_aa_plus: 4,
    lgbv_aa_2: 5,
    t2_aaa_minus: 6,
    t2_aa_plus: 7,
    t2_aa: 8,
    ncd_aaa: 9,
    ncd_aa_plus: 10,
    ncd_aa: 11,
  },
  // stats.debt_credit_curve.tenor (and analysis.debt_* tenor columns) —
  // ChinaBond STANDARD-TENOR tokens (Nd / Nm / Ny, codes 0..31 in ascending
  // maturity so ORDER BY tenor IS the term structure), followed by the three
  // composite MEAN tenors: 32 'all' (all standard tenors), 33 'short' (<= 1y),
  // 34 'long' (> 1y).
  bond_tenor: {
    '0d': 0,
    '7d': 1,
    '14d': 2,
    '21d': 3,
    '1m': 4,
    '1.5m': 5,
    '2m': 6,
    '2.5m': 7,
    '3m': 8,
    '4m': 9,
    '5m': 10,
    '6m': 11,
    '7m': 12,
    '8m': 13,
    '9m': 14,
    '10m': 15,
    '11m': 16,
    '1y': 17,
    '2y': 18,
    '3y': 19,
    '4y': 20,
    '5y': 21,
    '6y': 22,
    '7y': 23,
    '8y': 24,
    '9y': 25,
    '10y': 26,
    '15y': 27,
    '20y': 28,
    '30y': 29,
    '40y': 30,
    '50y': 31,
    all: 32,
    short: 33,
    long: 34,
  },
  // static.debt_classification.credit_rating — the rating a ChinaBond
  // CREDIT curve is graded at. Code order is the rating ladder high → low;
  // AA(2) is ChinaBond's second layer inside the AA grade (its weaker
  // half). The un-rated treasury curve ('cgb') carries no code (NULL).
  credit_rating: { aaa: 0, aaa_minus: 1, aa_plus: 2, aa: 3, aa_2: 4 },
  // stats.debt_cds.cds_index — WHICH ChinaMoney CDS index (CFETS-SHCH
  // CDS指数, chinamoney.com.cn/chinese/cdsindx) a row quotes. Code order is
  // the site's index tab order (the CDSIndexList record order): the
  // flagship high-grade index first, then the private-enterprise index,
  // then the three thematic CBR indexes. The key is the downloads' index
  // slug and source-file prefix (cds_his_<key>_YYYY).
  cds_index: {
    high_grade: 0,
    private_ent: 1,
    yrd: 2,
    sci_tech: 3,
    carbon_neutral: 4,
  },
  // 4 = debt: the ChinaBond yield-curve domain (NOT a security class —
  // static.debt_classification curve x bond_tenor series, 'cgb_10y'
  // code shape) — the oracle tier's debt run scope
  // (analysis.oracle_signals sec_type=4). macro (5) is likewise a SCOPE,
  // not a security class: the US + Global + CN macro series domain
  // (stats.macro_classification.code — 'ust', 'SPX', 'GC', 'Au99.99',
  // 'omo_rate', 'lpr_1y', …)
  // — the analysis.mov_ave* family's macro run scope. exchange (6) is the
  // SIGNALS RISKS page's EXCHANGE scope (2026-12-09, user-directed "add in
  // classification a new scope exchange, that maps margins exchange"): the
  // two venues' official market-wide margin totals
  // (analysis.exchange_margin_summary; codes 'SS' / 'SZ') — a SCOPE, not a
  // security class.
  sec_type: {
    etf: 0,
    index: 1,
    stock: 2,
    industry: 3,
    debt: 4,
    macro: 5,
    exchange: 6,
  },
  // monitor.src_data_audit.src_type — which source dataset a coverage-audit
  // row covers (the Source Data Audit's type axis). 0..2 repeat the sec_type
  // numbers + labels the audit column carried until 2026-11-28; news /
  // ai_daily are the text datasets (builds.text) — never security classes.
  src_type: { etf: 0, index: 1, stock: 2, news: 3, ai_daily: 4 },
  pair_grain: { index: 0, industry: 1 },
  attribution_type: { equal: 0, trading_amt: 1 },
  trade_side: { BUY: 0, SELL: 1 },
  // strategy.forecast_next_day.direction — the ±kσ next-day scenario's
  // side of the move
  forecast_direction: { down: 0, up: 1 },
  // strategy.forecast_next_day.kernel_state — the kernel blend's decision
  // state at the forecast's synthetic bar (the _kernel STATE_* codes)
  kernel_state: { inactive: 0, gate: 1, amplify: 2, nullify: 3 },
  // monitor.external_resource_audit (sub_type's domain is selected by
  // resource_type: http -> ext_http_source, llm -> ext_llm_provider)
  ext_resource: { http: 0, llm: 1 },
  ext_http_source: {
    sse: 0,
    szse: 1,
    bse: 2,
    cffex: 3,
    csindex: 4,
    cnindex: 5,
    chinabond: 6,
    shibor: 7,
    huatai: 8,
    eastmoney: 9,
    cninfo: 10,
    gov: 11,
    pboc: 12,
    zhihu: 13,
    sina: 14,
    // zhipu joins as an HTTP source for static.secret_config's
    // web_search rows (the BigModel web_search endpoint) — the audit
    // itself records zhipu traffic as ext_llm_provider.
    zhipu: 15,
    // E Fund fund-site family (downloads.etf.efunds.*): the efundcf.com.cn
    // detail pages and the www/api.efunds.com.cn fundlist/assetinfo backends.
    efunds: 16,
    // SGE 上海黄金交易所 (downloads.macro.gold_silver): the sge.com.cn
    // daily spot bars backend.
    sge: 17,
    // Binance public market-data mirror (downloads.macro.gold_silver):
    // data-api.binance.vision — the BTC/ETH daily klines backend.
    binance: 18,
    // ChinaMoney 中国货币网 (downloads.bond.chinamoney): the CFETS
    // money-market portal — the FrrHis repo-fixing (回购定盘利率 FR/FDR)
    // backend. The shibor site is chinamoney-built but a separate host.
    chinamoney: 19,
    other: 99,
  },
  // dummy = the offline test double (test/dummy_langgraph at the
  // project root — the always-present inactive llm secret_config row);
  // local = the resident local-model host's REAL chat model
  // (server_cluster.llm — the cluster's llm area, e.g. onejev-1.6-4b —
  // registry-only label, the audit records the transport's own name);
  // tencent = the Tencent TokenHub unified MaaS gateway's
  // OpenAI-compatible chat surface (the hy4 chat models, e.g.
  // hy4-flash — the DEFAULT llm secret_config row, is_default)
  ext_llm_provider: { zhipu: 0, dummy: 1, local: 2, tencent: 3, other: 99 },
  // static.secret_config.secret_type — the credential family (the row's
  // provider domain is selected by it: llm / jev / tokenization / ocr /
  // pdf_parse -> ext_llm_provider, web_search -> ext_http_source;
  // jev = the local-model host's Jev / System One decision model,
  // tokenization = its StructBERT word segmenter, ocr = its PaddleOCR-VL
  // transcriber, pdf_parse = its PDF-Extract-Kit parsing model — all
  // retyped out of llm 2026-11-11)
  secret_type: { llm: 0, web_search: 1, jev: 2, tokenization: 3, ocr: 4, pdf_parse: 5 },
  // static.secret_config.sub_type — the credential SERVICE TIER, one
  // shared domain across both secret_types (general = the standard
  // tier — glm flash chat, the offline dummy, generic content search;
  // pro = the paid-pro tier — the zhipu search_pro web-search engine)
  secret_sub_type: { general: 0, pro: 1 },
  // static.secret_config.input_modality / output_modality — the MODALITY
  // PROFILE a credential's model accepts / produces, one shared domain
  // across both columns (text+vision = the VLM case, glm-5.3-flash;
  // text+image-gen = image output; image = IMAGES ONLY in, no text part
  // — the OCR lane; default 0 = plain text)
  llm_modality: { text: 0, "text+vision": 1, "text+image-gen": 2, audio: 3, image: 4, other: 99 },
  // monitor.db_health (replication_state is the WAL shipping state as seen
  // from the SAMPLED instance; none = no standby attached / receiver absent)
  db_instance: { primary: 0, replica: 1 },
  db_replication_state: {
    streaming: 0,
    catchup: 1,
    startup: 2,
    backup: 3,
    stopping: 4,
    connecting: 5,
    stopped: 6,
    none: 99,
  },
  // monitor.db_table_audit.write_flag + monitor.db_table_alert.severity —
  // the per-table workload audit's write-heavy verdict ((ins+upd+del
  // rows)/s over the sample window vs the fixed amber/red thresholds).
  // Code order is semantic: best -> worst.
  db_write_flag: { ok: 0, amber: 1, red: 2 },
  db_stmt_kind: { read: 0, write: 1, other: 99 },
  // maintenance.src_data_backup — the maintainer backup audit's robocopy
  // batch scope (mode) and outcome (status, from robocopy's exit bits:
  // 0-3 ok, 4-7 mismatches, 8+ failures)
  backup_mode: { full: 0, incremental: 1 },
  backup_status: { ok: 0, partial: 1, failed: 2 },
  // monitor.non_daily_task_state.state — the identity-grounded
  // completeness verdict of one non-daily orchestration task; the
  // maintainer's Saturday backfill re-runs 'missing' weekly until loaded.
  // Code order is semantic: unknown -> complete -> missing -> check errored.
  non_daily_state: { unknown: 0, complete: 1, missing: 2, check_failed: 3 },
  // monitor.non_daily_task_state.run_state — the chunked-run header of one
  // non-daily task (the _common.non_daily_progress engine writes it, the
  // NonDailyOps reaper flips dead runs to 'interrupted'). Code order is
  // semantic: idle -> running -> interrupted -> done / failed.
  non_daily_run_state: { idle: 0, running: 1, interrupted: 2, done: 3, failed: 4 },
  // monitor.non_daily_progress.state — the per-work-item resume ledger of
  // the same chunked runs ('done' skipped on resume, 'failed' retried,
  // 'running' re-opened when the run was reaped). Code order is semantic:
  // pending -> running -> done -> failed.
  non_daily_chunk_state: { pending: 0, running: 1, done: 2, failed: 3 },
  // monitor.orchestration_task_state.state — the ARRANGEMENT verdict of
  // one orchestration-tier service (the monitor area's OrchestrationArranger
  // computing the service_config freq window vs the last successful exit,
  // the same rule as the UI run guard's freq auto-skip, or — for a service
  // with a declared data pre-check — from what that pre-check found): due =
  // run it in the arranged pass; not_due = the freq window holds (or once +
  // a success ever) or the pre-check found no work — the nightly chain
  // skips the step instead of spawning a no-op. Code order is semantic:
  // unknown -> due -> not_due.
  orchestration_plan_state: { unknown: 0, due: 1, not_due: 2 },
  // monitor.orchestration_task_state.basis — the EVIDENCE behind the
  // arrangement verdict: calendar = no data pre-check declared, the
  // freq-calendar rule decided; the rest are the nightly chain's data
  // pre-check over the latest closed sessions (data_present = every
  // expected session is in the service's data table;
  // db_missing = a session is absent and no source-csv stage applies;
  // csv_present = absent from the table but its source csv is downloaded;
  // csv_missing = absent and not downloaded either; check_failed = the
  // pre-check errored — the service runs fail-open).
  orchestration_plan_basis: {
    calendar: 0,
    data_present: 1,
    db_missing: 2,
    csv_present: 3,
    csv_missing: 4,
    check_failed: 5,
  },
  // monitor.caution_log — the cross-service caution trail. source: where
  // the row came from (a running service error, an AI-found suspicion, a
  // manually-noted pending bug); severity_level: how bad it is (code
  // order is semantic, best -> worst — service errors default to 'error',
  // AI suspicions to 'warning', AI [CRITICAL] findings are 'critical').
  caution_source: { service: 0, ai: 1, manual: 2 },
  caution_severity: { info: 0, warning: 1, error: 2, critical: 3 },
  // monitor.service_command.command — the downward command mailbox for
  // running children (Phase 4 of the 2026-11-21 control unification
  // plan): the cooperative commands a child claims+consumes from its
  // heartbeat-thread poll; SIGTERM stays the backstop.
  service_command: { flush_now: 0, pause: 1, resume: 2 },
  // monitor.service_heartbeat.progress_phase / progress_state — the
  // child-REPORTED progress at its safe checkpoints (the three-phase
  // machine per run; the run state — a FRESH beat with 'paused' is a
  // deliberate pause, not a wedged runtime). NULL columns = never
  // reported.
  progress_phase: { downloading: 0, reading: 1, writing: 2 },
  progress_state: { running: 0, pausing: 1, paused: 2, done: 3 },
  // monitor.host_health.watchdog_state — the root cache-watermark
  // watchdog's state at sample time (the 75%/65% page-cache drop loop
  // scripts/wsl_cache_watchdog.sh runs as root from the WSL boot hook;
  // the Computer tab's watchdog strip). Code order = the loop's health
  // order, best -> worst; NULL column = the watchdog never wrote a
  // status.
  cache_watchdog_state: { ok: 0, reclaiming: 1, degraded: 2, stale: 3 },
  // monitor.host_health.mode — which mode a host sample row carries
  // (the Computer tab's feed): 0 intraday = the resident's per-pass
  // hardware sample (the live feed); 1 archive = the maintainer's
  // computed daily aggregate (the intraday rows are the source of
  // truth). is_archive is the row's filter twin of mode = 1.
  host_health_mode: { intraday: 0, archive: 1 },
  // analysis_signals.analysis_cache.kind — the generic
  // intermediate-result cache's tenant (which analysis owns the row)
  analysis_cache_kind: { boost_derivation: 0 },
  // the kind of PORTFOLIO an analysis_signals.portfolio_signal_rules
  // row groups (the portfolio tier's OWN vocabulary — what the code IS
  // as a portfolio, not the signal family): 0 = the two-leg long–long
  // negatively-correlated hedge pair ('A~B' composite code)
  portfolio_type: { neg_corr_hedge_pair: 0 },
  // WHICH PORTFOLIO RULE a portfolio_signal_rules row is within its
  // portfolio_type (2026-10-25 split — one row per code x type x sub;
  // the registered mov_rsi cells map INTO these rows through
  // signal_rule_ids only): 0 = the trio co-wash (hp_entry_trio),
  // 1 = the long-short spread entry/exit (hp_entry_/hp_exit_spread),
  // 2 = the DEBT-mode wash (hp_debt_wash — 2026-11-29, pair code
  // '<index>~<curve>_<tenor>': the ChinaBond yield legs),
  // 3 = the DEBT-mode blow-off mirror (hp_debt_blowoff — 2026-12-02,
  // the both-directions rule: SELL index / BUY bond on its own row)
  portfolio_sub_type: { trio_wash: 0, spread: 1, debt_wash: 2, debt_blowoff: 3 },
  // quantitative roof/floor level estimate methods
  // (analysis.mov_ave_spreads_roof_floor_estimates.method; median = the
  // cross-method consensus row)
  roof_floor_method: { trendline: 0, donchian: 1, quantile: 2, channel: 3, boll: 4, median: 5 },
  // rise/fall leg state off a whole-window extreme
  // (analysis.mov_ave_spreads_roof_and_floor_lines.rise_over_period /
  // fall_over_period; the column picks the reading — rise 1 = rising,
  // fall 1 = falling)
  extreme_leg: { at_extreme: 0, extending: 1 },
  // rebound-audit outcome of a recorded extreme
  // (analysis.mov_ave_spreads_roof_floor_rebounds.outcome)
  rf_rebound_outcome: { no_rebound: 0, never_retested: 1, held: 2, broken: 3, unresolved: 4 },
  rf_leg_side: { rise: 0, fall: 1 },
  rf_speed_state: { fall_fast: 0, balanced: 1, rise_fast: 2 },
  rf_relief_state: { one_way: 0, mild_relief: 1, choppy: 2 },
  // llm.llm_qa_by_research.logic_label — the dominant investing logic a
  // research-logic Q&A row classifies; 99 other = the fallback (did not
  // fit / unclassifiable). First llm.* LLM-layer enum converted
  // (2026-10-27)
  research_logic: {
    growth: 0,
    value: 1,
    dividend: 2,
    commodity: 3,
    cyclical: 4,
    defensive: 5,
    quality: 6,
    theme: 7,
    other: 99,
  },
  // llm.ai_prompts.prompt_type — the prompt row's role in a deep-agent
  // run: 0 system = the run's standing prompt, 1 skills = an approach
  // instruction (the UI Skills picker's rows), 2 plan = a
  // generation-plan prompt, 3 internal = the agent's own machinery
  // prompt (seeded from the Python constants, hidden from the picker),
  // 4 tool = a tool description (one row per model-callable tool,
  // seeded from the deep-agent tool classes' DEFAULT_DESCRIPTION
  // constants by static/ai_prompts/10_tool_prompts.sql, overriding the
  // built-in schema text fail-soft at run start; hidden from the
  // picker). Second llm.* LLM-layer enum converted (2026-10-29), tool
  // added 2026-11-02
  prompt_type: { system: 0, skills: 1, plan: 2, internal: 3, tool: 4 },
  // llm.deep_agent_contexts.kind — which payload a context row carries.
  // Code order = the run's data flow: the plan node's plan JSON, each
  // step's input notes and tick result note, a spawned subagent's final
  // answer, the runner's HARDCODED result node's fixed output (the
  // run's final answer document — the UI Result view's display source),
  // the supervisor node's main-path review (2026-11-02), and a MIDDLE
  // graph's final output node payload (the CUSTOM graph's synthesis —
  // what the next graph in the three-graph chain reads as its input,
  // 2026-11-06). Third llm.* LLM-layer enum converted (2026-10-31)
  agent_context_kind: {
    plan: 0,
    'step-input': 1,
    'step-result': 2,
    'subagent-result': 3,
    'final-result': 4,
    'supervisor-review': 5,
    'graph-output': 6,
  },
  // llm.deep_agent_langgraph_templates.type — which of a run's three
  // chained LangGraphs a template drives (the three-graph refactor,
  // 2026-11-06): 0 plan = a saved plan template (reuse skips the
  // planning session), 1 custom = a saved custom-graph step set
  // (reserved — the on-demand graph the planner builds is type custom
  // at runtime), 2 result = the result graph's fixed four-review-wave
  // definition (the seeded default-result-wave row). Fifth llm.*
  // vocabulary converted (2026-11-06)
  langgraph_type: { plan: 0, custom: 1, result: 2 },
  // The Thread Graph's "agent steps" list (state_agent_steps.sql view) —
  // which kind of step a row is (2026-11-12): 0 inference = one LLM
  // request, 1 spawn = one spawned sub node collapsed (input = the fresh
  // spawn prompt, output = the sub node's FINAL output; intermediates
  // stay at the child node). 2 decision = one System One (jev) decision
  // read, 3 tokenization = one StructBERT segmentation op — both in
  // llm.deep_agent_aux_steps, never loaded into an LLM context.
  agent_step_type: {
    inference: 0,
    spawn: 1,
    decision: 2,
    tokenization: 3,
    // 4 fork (2026-11-13) = one inherit-context sub node collapsed — the
    // child CONTINUED a deep copy of its parent's transcript
    // (deep_agent_states.child_kind 1) instead of starting fresh.
    fork: 4,
  },
  // llm.deep_agent_states.child_kind — how a child state row
  // (parent_state_id set) was raised (2026-11-13): 0 spawn = a
  // FRESH-context sub node (spawn_subagent — goal + business context
  // only, never the parent transcript), 1 fork = an INHERIT-context
  // sub node (fork_subagent — continues a deep copy of the parent's
  // transcript plus a fork directive, foreground — the parent awaits).
  // NULL = a top-level row (not a child); child rows predating the
  // column read as spawn. Seventh llm.* vocabulary.
  agent_child_kind: {
    spawn: 0,
    fork: 1,
    // 2 abandoned (2026-11-13) = the drift fork's ABANDONED pre-fork
    // tail stub — the drifted segment after the fork point, settled
    // skipped with the drift note; the canvas demotes it to the
    // right-side edge path beside the forked continuation.
    abandoned: 2,
    // 3 resume (2026-11-15) = the SUPERVISOR FAILURE-FORK RECORD —
    // a record row the repair lane writes under a failed step it
    // handled (the fork action on the UI: the failed attempt as a RED
    // DEAD-END BRANCH, settled failed): the retry writes it as the
    // flip clears the parent's error, a no-action verdict beside the
    // still-failed row; carries the prior attempt's error and the
    // verdict note as its title; never routed.
    resume: 3,
  },
  // text.search_lexicon_df.search_table — which searchable table a
  // high-DF lexeme row's document frequency counts (the >= 25%-DF set
  // MCP text_search reads to pick its ranking strategy). Code order =
  // TSV_SPECS order (_common/tokenization/search_indexing.py).
  search_table: {
    news: 0,
    news_comments: 1,
    news_digestions: 2,
    llm_qa: 3,
    llm_qa_by_ask: 4,
    llm_qa_by_research: 5,
  },
  // text.news_digestions.category — the discourse category of a digested
  // article (the fake-news detector's classification lane, 2026-11-17):
  // what KIND of text the item is decides what "fake" can even mean.
  // 0 discussion = asks / invites discussion (most zhihu items — 明天
  // 怎么走？), 1 analysis = evidence-based market analysis, 2 opinion =
  // a personal stance without a definite call, 3 statement = an EXPLICIT
  // directional call (明天涨) — the only category the disingenuous-
  // question fake verdict builds on; 99 other = read not confident (and
  // the legacy-row default).
  news_category: {
    discussion: 0,
    analysis: 1,
    opinion: 2,
    statement: 3,
    other: 99,
  },
  // text.news_providers.news_type — the origin's MEDIA type (2026-11-21):
  // what kind of outlet an origin is, read against the audit metrics (a
  // fake share concentrated in social_media origins is the expected
  // shape; the same share in financial_report is the alarm). Derived
  // from source by the registry sync's classify; everything unmapped
  // defaults to news_article (the scraped-portal norm).
  news_type: {
    news_article: 0,
    financial_report: 1,
    social_media: 2,
    ai_digest: 3,
    other: 99,
  },
  // text.news_providers.provider_type — the origin's PROVIDER family
  // (2026-11-27): who runs the outlet; the coarse bucket the News page's
  // provider menu groups by (provider_type → provider → author; the
  // sibling news_type domain is the outlet's MEDIA type). Derived from
  // source by the registry sync's classify; unmapped sources are scraped
  // web portals (the long-tail default).
  provider_type: {
    prc_gov: 0,
    social_media: 1,
    ai_digest: 2,
    web: 3,
    other: 99,
  },
  // static.fin_sentiment_dict.polarity — the CFSD 中文金融情感词典
  // (姜富伟/孟令超/唐国豪, 8,793 words — LM translate + word2vec expand,
  // A-share validated) word's polarity (2026-11-21). 2 both = the 21
  // words the source lists in BOTH sheets (context-dependent sign —
  // 冷静/大胆/揭示); the PK(word) table stores one row per word, so they
  // carry their own code. Source of record: the seeds under
  // database/sql/static/fin_sentiment_dict/.
  fin_dict_polarity: {
    negative: 0,
    positive: 1,
    both: 2,
  },
  // text.news_text_daily.scope_kind — which scope a daily news-text row
  // speaks for (2026-11-22; reshaped 2026-12-12): 0 market_all = THE
  // market scope, the only produced one (the digested articles about the
  // market, read vs the SSE Composite, split per news_source_class);
  // 1 market_recap, 2 industry and 3 sector are LEGACY rows — no longer
  // produced, the codes stay so the stored rows keep decoding.
  news_scope_kind: {
    market_all: 0,
    market_recap: 1,
    industry: 2,
    sector: 3,
  },
  // text.news_text_daily.source_class — WHICH kind of source the day's
  // mood is read from (2026-12-12). The market link differs by class
  // (2023+ same-day r with the index return: social 0.66 / web 0.14 /
  // official 0.02), so each class carries its own row and is never
  // blended: 0 all = every class together, 1 social = provider_type
  // social_media, 2 official = provider_type prc_gov, 3 web =
  // provider_type web / ai_digest / other.
  news_source_class: {
    all: 0,
    social: 1,
    official: 2,
    web: 3,
  },
  // text.news_digestions.importance_rank — the article's policy-importance
  // rank (2026-12-07), the threshold-mapped jev score read over the 3-level
  // policy-importance criteria. Code order = ascending importance: 0
  // general = ordinary market information, 1 ministry = concrete policy
  // moves by the economic ministries (央行 / 发改委 / 财政部 / 证监会 …),
  // 2 central = the top-tier official meetings and top-leadership
  // economic statements (中央经济工作会议, 政治局会议, 中央财经委员会,
  // 国务院常务会议 on the economy, 重大刺激政策). NULL on a row = not
  // ranked (below the official keyword gate or not yet read).
  news_importance: {
    general: 0,
    ministry: 1,
    central: 2,
  },
  // text.news_topic_presence.topic_kind (+ news_topic_keywords) — which
  // family a news topic of the keyword-presence panel belongs to
  // (2026-12-13). A topic is one category of static.keyword_maps: 0
  // industry = the keywords mapped to one sec_classification industry_id
  // (carried in industry_id), 1 market_state = a market-state word family
  // (its kw_market code in category_code), 2 theme = a macro-policy theme
  // (its kw_theme code in category_code).
  news_topic_kind: {
    industry: 0,
    market_state: 1,
    theme: 2,
  },
  // text.news_topic_presence.trend_level — how far a topic's keyword
  // presence rose above its own trailing baseline that trading day.
  // Code order = rising increment (article floors ride the z cuts): 0
  // none, 1 elevated = z >= 1.5 on >= 2 articles, 2 burst = z >= 2 on >= 3
  // articles (the trending cut), 3 strong = z >= 3 on >= 5 articles. A
  // same-day reading of the topic's underlying, never a forecast.
  news_trend_level: {
    none: 0,
    elevated: 1,
    burst: 2,
    strong: 3,
  },
  // text.news_images.is_ocr_done — the news image stage's settled outcome
  // per DISTINCT image (sha256 of the bytes), in the stage's reading order
  // (2026-12-14): 0 gate_other = the jev gate read it neither a text
  // screenshot nor a stats chart (anchor stays untouched); 1 text_ocr_done
  // = OCR transcribed (the stored reading rebuilds later rows' ocr fences);
  // 2 chart_done = the cloud chart comprehension read; 3 ocr_unusable =
  // the transcription failed the junk guard. Rows exist only in these
  // settled states — a failed read writes nothing and retries next run.
  news_image_state: {
    gate_other: 0,
    text_ocr_done: 1,
    chart_done: 2,
    ocr_unusable: 3,
  },
  // static.keyword_maps — the seeded keyword → category map for news-text
  // auditing (2026-11-01). category_type picks the family; category_code
  // decodes via kw_market (market-state description: 下跌 → px_dn, 放量 →
  // vol_up, …) or kw_theme (macro-policy theme) depending on the type.
  // skip (3) = the low-semantic function-word vocabulary (其实/也/就是说;
  // the/a/of — en rows carry language=1) the search-index tokenization
  // drops — never extracted, both target columns NULL. 4..7 (adj / adv /
  // adv_noun / adv_verb) = the grammatical modifier components (大幅/强势/
  // 高位/持续) the keyword n-gram matcher composes with the market verbs —
  // kept in token streams, never extracted, both target columns NULL.
  // 8 funding / 9 official = the jev-verdict KEYWORD GATES: a
  // title/content match against the family's rows admits the article to
  // the funding-inflow / policy-importance jev read — never extracted,
  // both target columns NULL.
  kw_category_type: {
    industry: 0,
    market: 1,
    broadmarket: 2,
    skip: 3,
    adj: 4,
    adv: 5,
    adv_noun: 6,
    adv_verb: 7,
    funding: 8,
    official: 9,
  },
  kw_market: {
    px_up: 0,
    px_dn: 1,
    sharp_up: 2,
    sharp_dn: 3,
    gap_up: 4,
    gap_dn: 5,
    limit_up: 6,
    limit_dn: 7,
    rebound: 8,
    pullback: 9,
    vol_up: 10,
    vol_dn: 11,
    divergence: 12,
    bullish: 13,
    bearish: 14,
    volatile: 15,
    mood: 16,
    position: 17,
    break_up: 18,
    break_dn: 19,
  },
  // static.keyword_maps.parts_of_speech — the keyword's dominant lexical
  // class: verb = predicates (incl. adjectives), noun_verb = dual-class
  // words (回调 as "a pullback" / "to pull back"), noun = things,
  // function = 虚词 (the skip rows' adverbs/conjunctions/particles).
  kw_pos: { noun: 0, verb: 1, noun_verb: 2, function: 3 },
  // static.keyword_maps.language — the keyword's language: the seed files
  // default to zh; the English rows in statics/08_seed_english.sql carry
  // en explicitly.
  kw_language: { zh: 0, en: 1 },
  kw_theme: {
    economy: 0,
    monetary: 1,
    fiscal: 2,
    trade: 3,
    reform: 4,
    employment: 5,
    environment: 6,
    demographic: 7,
    investment: 8,
    consumption_macro: 9,
    prices: 10,
    industrial_policy: 11,
    financial_stability: 12,
  },
  // strategy.portfolio_classification / portfolio_performance — which
  // strategy surface's universe the portfolio rows mirror (1 pairs /
  // 2 multi reserved)
  portfolio_mode: { singleton: 0, pairs: 1, multi: 2 },
  // strategy.portfolio_classification.category — the Portfolio tab's 4
  // buckets: 0/1 the classification-driven debt split, 2/3 the equity
  // split by the defensive score rule
  portfolio_category: {
    debt_treasury: 0,
    debt_credit: 1,
    equity_defensive: 2,
    equity_high_vol: 3,
  },
  // strategy.training_trials.stage — which stage of the kernel trainer's
  // HIERARCHICAL search evaluated a trial (search.py: Stage A gate →
  // Stage B history → Stage C scaling — the amplification and the valuation /
  // risk / position confidence scalers, one exhaustive grid since 2026-12-14;
  // amplify 3 / today 4 = the two stages of runs recorded before the merge);
  // NULL = a pre-staged flat-sweep row
  training_stage: { baseline: 0, gate: 1, history: 2, amplify: 3, today: 4, scaling: 5 },
  // analysis.holiday_events.kind + analysis.holiday_days.to_kind / from_kind
  // — the market-closure taxonomy of the holiday / weekend study: the
  // plain weekend, a short public-holiday closure, a golden week or two
  // holiday closures bridged by fewer than 5 sessions
  holiday_kind: { weekend: 0, short_holiday: 1, long_holiday: 2 },
  // analysis.holiday_events.name / name_to — the festival a public-holiday
  // closure belongs to (rule-named off its calendar span)
  holiday_name: {
    new_year: 0,
    spring_festival: 1,
    qingming: 2,
    labour_day: 3,
    dragon_boat: 4,
    mid_autumn: 5,
    national_day: 6,
  },
  // analysis.holiday_study_days.scope — which codes of the sec_type the
  // row's cross-section aggregates over (the passed run scope)
  code_scope: { all: 0, important: 1, test: 2, codes: 3 },
};

/** code -> label, per domain. */
export const LABEL_DECODE: Record<LabelDomain, Record<number, string>> =
  Object.fromEntries(
    (Object.keys(LABEL_CODE) as LabelDomain[]).map((domain) => [
      domain,
      Object.fromEntries(
        Object.entries(LABEL_CODE[domain]).map(([label, code]) => [
          code,
          label,
        ]),
      ),
    ]),
  ) as Record<LabelDomain, Record<number, string>>;

/** Decode a coded value from a DB row to its label (response boundary). */
export function decodeLabel(
  domain: LabelDomain,
  code: number | null | undefined,
): string | null {
  if (code === null || code === undefined) return null;
  return LABEL_DECODE[domain][code] ?? null;
}

/** Map a request param to its code, or null when not a valid label. */
export function encodeLabelParam(domain: LabelDomain, value: string): number | null {
  const code = LABEL_CODE[domain][value];
  return code === undefined ? null : code;
}

/**
 * SQL scalar-subquery that decodes a SMALLINT label-code column to its
 * TEXT label via static.label_dim — SELECT-list use, keeps response rows
 * string-typed with zero TS churn. `col` is an internal SQL fragment
 * (column reference), never user input. The label_dim alias is `lbl` —
 * deliberately collision-proof so a QUALIFIED col reference (e.g.
 * `d.category` where the outer query aliases its table `d`) still
 * resolves against the outer query, not the decode subquery.
 */
export function labelDecodeSql(domain: LabelDomain, col: string): string {
  return `(SELECT lbl.label FROM static.label_dim lbl WHERE lbl.domain = '${domain}' AND lbl.code = ${col})`;
}

/**
 * SQL scalar-subquery giving a pool_size column its PRESENTATION order
 * (static.label_dim.sort_order — the pre-refactor alphabetical TEXT
 * order: all, large, mid, small), preserving API row order at
 * ORDER BY pool_size sites. Code order is semantic (small..all) and
 * would reorder listings.
 */
export const POOL_SIZE_SORT_SQL =
  "(SELECT d.sort_order FROM static.label_dim d WHERE d.domain = 'pool_size' AND d.code = pool_size)";
