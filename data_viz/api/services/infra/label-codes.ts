/**
 * Closed-vocabulary label <-> SMALLINT code maps — the TypeScript mirror
 * of static.label_dim (database/sql/static/01_label_dim.sql).
 *
 * CONVERTED columns (regime / side / action / weighting / rank_side /
 * pool_size / px_speed / vol_state / board / sec_owner_type /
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
  | 'oracle_action'
  | 'trend'
  | 'weighting'
  | 'rank_side'
  | 'pool_size'
  | 'pair_grain'
  | 'stock_change_bucket'
  | 'px_speed'
  | 'vol_state'
  | 'spread_verdict'
  | 'ma_alignment'
  | 'board'
  | 'sec_owner_type'
  | 'option_type'
  | 'skew_type'
  | 'contract_type'
  | 'macro_type'
  | 'asset_class'
  | 'credit_curve'
  | 'bond_tenor'
  | 'credit_rating'
  | 'sec_type'
  | 'src_type'
  | 'no_action_reason'
  | 'signal_amplifier'
  | 'signal_amplifier_type'
  | 'signal_amplifier_margin'
  | 'signal_amplifier_news'
  | 'signal_amplifier_erp'
  | 'attribution_type'
  | 'trade_side'
  | 'forecast_direction'
  | 'ext_resource'
  | 'ext_http_source'
  | 'ext_llm_provider'
  | 'secret_type'
  | 'secret_sub_type'
  | 'llm_modality'
  | 'db_instance'
  | 'db_replication_state'
  | 'db_write_flag'
  | 'backup_mode'
  | 'backup_status'
  | 'non_daily_state'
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
  | 'rf_rebound_outcome'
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
  | 'kw_category_type'
  | 'kw_market'
  | 'kw_pos'
  | 'kw_language'
  | 'kw_theme';

/** label -> code, per domain (mirror of static.label_dim). */
export const LABEL_CODE: Record<LabelDomain, Record<string, number>> = {
  regime: { calm: 0, hot: 1, panic: 2, quiet: 3, all: 4 },
  side: { top: 0, bottom: 1, flat: 2 },
  action: { buy: 0, sell: 1, wait: 2 }, // 2 wait (renamed from no_action 2026-10-16)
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
  // the OHLCV SUB-TYPE amplifier vocabulary (2026-11-18; the sub-type
  // axis of the 2026-11-20 two-level split): recurring day-level OHLCV
  // shapes that AMPLIFY (positive amplify_bp) or DISCOUNT (negative)
  // the bound signal families' claims on that day. Decoded by
  // signal_amplification_history.sub_type when the parent
  // amplifier_type = signal_amplifier_type.ohlcv
  signal_amplifier: {
    flush_washout: 0,      // 探底洗出: lower-wick top-decile flush + down close + heavy amount — BUY reversion
    gap_reclaim: 1,        // 低开收复: down open reclaimed by the close — BUY reversion
    breakout_confirm: 2,   // 放量突破确认: close above the prior high + heavy amount + strong close — BUY continuation
    spike_blowoff: 3,      // 冲高回落放量: upper-wick top-decile spike faded weak on heavy amount — SELL exit
    exhaustion_gap: 4,     // 高开低走竭尽: up open + red body — SELL exit
    dry_rebound: 5,        // 缩量弱反弹: up close on shrinking amount — BUY DISCOUNT (negative bp)
  },
  // the amplifier PARENT TYPE axis (2026-11-20): which DATA DOMAIN an
  // amplifier's day-level anatomy comes from —
  // signal_amplification_history.amplifier_type; the specific pattern
  // is the sub_type column (signal_amplifier when ohlcv,
  // signal_amplifier_margin when margin, signal_amplifier_news when
  // news, signal_amplifier_erp when erp)
  signal_amplifier_type: {
    ohlcv: 0,   // the K-line day anatomy amplifiers (gap / wick / volume shapes)
    margin: 1,  // the 融资融券 margin-balance level amplifiers (rz_balance vs its own trailing quantile bars)
    news: 2,    // the daily news-text MARKET-state amplifiers (the 2026-11-22 migrated news_wash rules)
    erp: 3,     // the equity-bond premium MARKET-state amplifiers (2026-11-29 — analysis.debt_equity_premium of the broad-market source index)
  },
  // the MARGIN sub-type vocabulary (the parent 'margin' branch): the
  // 融资余额 (rz_balance) LEVEL vs its own trailing-window quantile
  // bars — low balance = leverage washed out (low risk, price already
  // lower); high balance = leverage crowding (fragility)
  signal_amplifier_margin: {
    margin_washout: 0,  // 融资余额低位: rz_balance <= its trailing-252d q10 bar — BUY reversion amplification
    margin_crowding: 1, // 融资余额高位: rz_balance >= its trailing-252d q90 bar — SELL exit amplification
  },
  // the NEWS sub-type vocabulary (the parent 'news' branch,
  // 2026-11-22 — migrated from the deleted news_wash detection
  // family): the daily news-text MARKET state AMPLIFIES the existing
  // families' signals — the deep-negative states on the code's own
  // drop leg mark the capitulation washout (BUY reversion), the
  // weekly aggregates persist ~a quarter (un-gated), the euphoric
  // states on the drop leg are the "good news can't lift it"
  // divergence (BUY), and the weekly tone recovery is the one SELL
  // exit
  signal_amplifier_news: {
    sent_shock: 0,          // 情绪冲击: sent_z <= -2.0 on the drop leg — BUY reversion
    tone_panic: 1,          // 关键词情绪恐慌: lex_tone_z <= -1.5 on the drop leg — BUY reversion
    neg_wave: 2,            // 负面报道浪潮: flow_neg >= 5 on the drop leg — BUY reversion
    quiet_cov: 3,           // 报道异常冷清: flow_af <= -1.0 on the drop leg — BUY reversion (marginal)
    sent_euphoria: 4,       // 情绪亢奋背离: sent_z >= +1.5 on the drop leg — the divergence, BUY
    tone_euphoria: 5,       // 关键词亢奋背离: lex_tone_z >= +1.5 on the drop leg — the divergence, BUY
    week_neg_wave: 6,       // 周度负面浪潮: sum(flow_neg,5) >= 10 — BUY reversion
    week_tone: 7,           // 周度情绪恐慌: mean(lex_tone_z,5) <= -1.0 — BUY reversion (the strongest)
    week_shock: 8,          // 周度情绪冲击: mean(sent_z,5) <= -1.0 — BUY reversion
    shock_wave: 9,          // 情绪冲击浪潮: sent_z <= -1.5 & flow_neg >= 3 on the drop leg — BUY
    wave_disagree: 10,      // 情绪冲击分歧: the shock + wave + disp_z >= 1.0 — BUY (interaction)
    tone_disagree: 11,      // 负面声浪分歧: lex_tone_z <= -1.5 & disp_z >= 1.0 — BUY (interaction, strongest)
    week_tone_recovery: 12, // 周度情绪修复: wt crosses up through 0 after a deep episode — SELL exit
  },
  // the ERP sub-type vocabulary (the parent 'erp' branch, 2026-11-29):
  // the EQUITY-BOND PREMIUM (股债性价比 = 100/PE − the 10Y CGB yield) of
  // the broad-market source index — a MARKET-level valuation state
  // merged per DATE onto every code (the news precedent). A standalone
  // trigger has no edge at the 20-day horizon; an AMPLIFIER of the
  // fired families it does (temp_scripts/
  // erp_signal_vs_amplifier_study_2026-11-29.py)
  signal_amplifier_erp: {
    erp_cheap: 0,  // 股债性价比高位: erp_z_756 >= +1.0 — equities cheap vs bonds, BUY amplification
    erp_rising: 1, // 性价比回升: the premium above its trailing-60-row mean — the trend-confirmed cheap state, BUY
    erp_rich: 2,   // 股债性价比低位: erp_z_756 <= -1.0 — equities expensive vs bonds, SELL exit (momentum)
  },
  // the code's own trend classification in force for a signal_rules
  // cell (the PK member that makes rule_params per-PK; 2026-10-14;
  // rise/fall redefined 2026-10-15 as the RSI re-entry episodes —
  // 5 unknown the unclassified bucket, 4 'all' the POOLED stamp of
  // the sparse non-trend-split families, never a day state)
  trend: { top: 0, bottom: 1, rise: 2, fall: 3, all: 4, unknown: 5 },
  // analysis_signals family identifier (converted 2026-10-10)
  // hp_rsi (8, 2026-10-18 two-layer merge): the hedge_pairs family's
  // RSI-sourced orchestration layer — the components' existing rsi
  // signal rules (type 0) are the source, orchestrated into
  // hp_entry_legs_rsi / hp_exit_mkt_high / hp_catchup_rsi_hi
  signal_type: { mov_rsi: 0, bollinger: 1, ma_cross: 2, options_wall: 3, options_vix: 4, momentum: 5, rf_break: 6, hedge_pairs: 7, hp_rsi: 8,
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
    // news_wash (13) RETIRED 2026-11-22: migrated into the amplifier
    // tier (signal_amplifier_type 'news' — the news states AMPLIFY
    // existing signals, never create their own); code 13 stays
    // reserved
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
    // options_wall (2026-10-12): the OI-wall breach bars — ow_put /
    // ow_call the SERIES identities (thresholds only, no curves),
    // ow_put_025pct BUY VRP-gated / ow_call_025pct + ow_call_100pct
    // SELL (same-day wall basis). The 2026-10-13 hit-and-bounce
    // additions: ow_put_center_vrp BUY (the close within 1% above the
    // put zone CENTER, VRP-gated; _rej the VRP-fail twin) /
    // ow_call_approach_rally SELL (the close within 1.5% below the
    // call cap on an up-day)
    ow_put: 40,
    ow_call: 41,
    ow_put_025pct: 4100,
    ow_put_025pct_rej: 4101,
    ow_put_center_vrp: 4102,
    ow_put_center_vrp_rej: 4103,
    ow_call_025pct: 4200,
    ow_call_100pct: 4201,
    ow_call_approach_rally: 4202,
    // options_vix (2026-10-13): the vol-index fear-gauge configs over
    // the corr_20d value space — ovix_buy / ovix_sell the SERIES
    // identities (thresholds only, no curves): ovix_spike BUY (corr <
    // -0.8 & 5d vol slope > +10%), ovix_spike_hivol BUY (spike & vol
    // z252 > 1), ovix_rollover BUY (corr < -0.8 & the vol peak
    // confirmed rolling over), ovix_fear_unwind SELL (corr crosses up
    // through -0.5 after a deep-fear episode — the exit companion);
    // the 2026-10-14 populate additions — ovix_deep_hivol BUY (corr <
    // -0.8 & vol z252 > 0.5, no spike — the established-fear-regime
    // set) and ovix_spike_wide BUY (the panic spike, fear bar widened
    // to corr < -0.75)
    ovix_buy: 42,
    ovix_sell: 43,
    ovix_spike: 4300,
    ovix_spike_hivol: 4301,
    ovix_rollover: 4302,
    ovix_deep_hivol: 4303,
    ovix_spike_wide: 4304,
    // ovix_panic_peak BUY (2026-10-15, the vol30 value space): vol
    // escalates >= 5% past its prior 120-session max while still
    // spiking (slope5 > +10%) AND spot below its 5-sessions-ago close
    // — the panic-PEAK escalation leg (fires at the crisis's new
    // extreme, not its onset; the downside leg separates fear from
    // upside euphoria)
    ovix_panic_peak: 4305,
    ovix_fear_unwind: 4400,
    ma252_ed12pct: 2101,
    // momentum (2026-10-15): the log-return momentum family — mom5 /
    // mom20 the FIXED 5/20d anchor SERIES, momshort / mommid / momlong
    // the VOL-ADAPTIVE lookback SERIES of analysis.mov_ave_momentum
    // (thresholds only, no curves): the nested 1/2/3% tail carve of
    // the axis's own trailing-10y log-return ln(1+momentum) quantile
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
    // ovix_atr_break (2026-10-16): the volatility-expansion breakout
    // (spot day-return in ATR units beyond k while vol slope5 fires)
    ovix_atr_break: 4306,
    // ovix_euphoria_peak SELL (2026-10-19): the panic-peak MIRROR —
    // exit timing on the blow-off top (vol > prior 120-session max x
    // 1.05 & slope5 > +10% & spot ABOVE its 5-sessions-ago close; the
    // upside-euphoria leg the buy legs exclude, 2024-10-08 the
    // canonical catch)
    ovix_euphoria_peak: 4307,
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
    // Short-Term-Tech RSI tail signals paired within ~5 days (entry),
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
    // family was migrated into the amplifier tier
    // (signal_amplifier_type 'news' + the signal_amplifier_news
    // vocabulary); the block stays reserved
  },
  weighting: { equal: 0, amt: 1 },
  rank_side: { HYPE: 0, DRAIN: 1 },
  pool_size: { small: 0, mid: 1, large: 2, all: 3 },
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
  board: { MAIN: 0, STAR: 1, GEM: 2, BSE: 3 },
  sec_owner_type: {
    fund_manager: 0,
    broker: 1,
    asset_manager: 2,
    insurance: 3,
    bank: 4,
    company: 5,
    other: 6,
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
  // stats.debt_credit_curve.credit_curve — WHICH ChinaBond credit-bond
  // yield curve a row prices (converted at birth 2026-11-28). Code order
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
  // stats.debt_credit_curve.tenor — the ChinaBond STANDARD-TENOR token (the
  // source 标准期限说明 column verbatim: Nd / Nm / Ny). Code order is
  // semantic: ascending maturity, so ORDER BY tenor IS the term structure.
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
  },
  // static.debt_classification.credit_rating — the rating a ChinaBond
  // CREDIT curve is graded at. Code order is the rating ladder high → low;
  // AA(2) is ChinaBond's second layer inside the AA grade (its weaker
  // half). The un-rated treasury curve ('cgb') carries no code (NULL).
  credit_rating: { aaa: 0, aaa_minus: 1, aa_plus: 2, aa: 3, aa_2: 4 },
  // 4 = debt: the ChinaBond yield-curve domain (NOT a security class —
  // static.debt_classification curve x bond_tenor series, 'cgb_10y'
  // code shape) — the oracle tier's debt run scope
  // (analysis.oracle_signals sec_type=4).
  sec_type: { etf: 0, index: 1, stock: 2, industry: 3, debt: 4 },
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
  // provider domain is selected by it: llm / jev / tokenization ->
  // ext_llm_provider, web_search -> ext_http_source; jev = the
  // local-model host's Jev / System One decision model,
  // tokenization = its StructBERT word segmenter — both retyped out of
  // llm 2026-11-11)
  secret_type: { llm: 0, web_search: 1, jev: 2, tokenization: 3, ocr: 4 },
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
  // '<index>~<curve>_<tenor>': the ChinaBond yield legs)
  portfolio_sub_type: { trio_wash: 0, spread: 1, debt_wash: 2 },
  // quantitative roof/floor level estimate methods
  // (analysis.mov_ave_spreads_roof_floor_estimates.method; median = the
  // cross-method consensus row)
  roof_floor_method: { trendline: 0, donchian: 1, quantile: 2, channel: 3, boll: 4, median: 5 },
  // rebound-audit outcome of a recorded extreme
  // (analysis.mov_ave_spreads_roof_floor_rebounds.outcome)
  rf_rebound_outcome: { no_rebound: 0, never_retested: 1, held: 2, broken: 3, unresolved: 4 },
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
  // text.news_text_daily.scope_kind — which scope a daily news-text
  // metric row speaks for (2026-11-22). Code order = market breadth:
  // 0 market_all = every digested article that day (vs the SSE
  // Composite), 1 market_recap = the BROAD_SSE-tagged recap subset
  // (the CFSD source-class split), 2 industry = EVENT-DAY rows per
  // industry_id (a row only on article-days — the daily-index grain is
  // infeasible at ~1-2 articles/industry-day), 3 sector = EVENT-DAY
  // rows per sector_id (the industry rows rolled UP the taxonomy to
  // the L1 parent sector — text.news.sector_id).
  news_scope_kind: {
    market_all: 0,
    market_recap: 1,
    industry: 2,
    sector: 3,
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
  kw_category_type: {
    industry: 0,
    market: 1,
    broadmarket: 2,
    skip: 3,
    adj: 4,
    adv: 5,
    adv_noun: 6,
    adv_verb: 7,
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
