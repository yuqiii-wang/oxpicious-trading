"""Closed-vocabulary label <-> SMALLINT code maps (the label-code contract).

static.label_dim (database/sql/static/01_label_dim.sql, seed rows in the
sibling 10..60 purpose files) is the DB-side
source of truth for the label-code domains; this module is the Python
mirror read/written by the pipelines. temp_scripts/check_label_dim.py
asserts the two stay identical and prints the TypeScript mirror for
data_viz/api (services/label-codes.ts).

The codes exist so label columns NEVER ride cudf.pandas frames as
strings (the cudaErrorIllegalAddress class of 26.08: string host
transfer after sort/merge/concat). Inside a frame a converted label is
an int16 code end-to-end; decode to strings ONLY at the API boundary
(TS decodes) or for display/logging — never mid-compute.

CONVERTED domains (target columns SMALLINT, 0-based; codes live in the
DB — nullable exceptions noted):
  regime      calm=0 hot=1 panic=2 quiet=3
              (== builds.market_regimes.config.REGIMES tuple order, which
              is also lexicographic — ORDER BY code == ORDER BY label)
  side        top=0 bottom=1 flat=2 (flat: the price-vs-amt registry only)
  action      buy=0 sell=1
  weighting   equal=0 amt=1
  rank_side   HYPE=0 DRAIN=1
  pool_size   small=0 mid=1 large=2 all=3
              (semantic order — differs from the old alphabetical TEXT
              order; API sites order via decode, not ORDER BY code)
  aggregation_src index=0 etf=1 stock=2 all=3
              (stats.industry_basic_stats — which member universe the row
              aggregates; semantic order, union code last like pool_size;
              3 = the blended composite every consumer reads)
  px_speed    sharp_dn=0 slow_dn=1 flat=2 slow_up=3 sharp_up=4
              (signed semantic order)
  vol_state   shrink=0 normal=1 heavy=2
  board       MAIN=0 STAR=1 GEM=2 BSE=3
              (NULLable in stats.stock_identity — the source row may
              carry no board)
  sec_owner_type  fund_manager=0 broker=1 asset_manager=2 insurance=3
                  bank=4 company=5 other=6 fund=7 state=8 individual=9
                  (NULLable: stats.sec_issuers.type — the ISSUER registry,
                  which itself only uses 0-5; stats.sec_holders.type +
                  stats.sec_holder_positions.holder_type — the HOLDER
                  domain, where 7 fund / 8 state / 9 individual extend
                  the vocabulary)
  sec_owner_sub_type  state_fund=0 state_insurance=1 state_bank=2
                  state_broker=3 state_fund_manager=4
                  state_asset_manager=5 state_company=6
                  (NULLable in stats.sec_holders.sub_type +
                  stats.sec_holder_positions.sub_type — the STATE-OWNED
                  refinement selected by the parent sec_owner_type:
                  state_<business> = a state-owned entity at that
                  business class; NULL = not state-owned. The holder
                  domain's type / sub_type are the verdict of the JSON
                  rule database/sec_statics/holder_type_rules.json —
                  the class of whoever OWNS the account (2026-12-05,
                  user-directed: 人寿保险 accounts are insurance, not
                  fund; re-derive with builds.financial_report
                  --reclassify) — no classification lives in Python)
  contract_type   index=0 bond=1 (futures)
  sec_type   etf=0 index=1 stock=2
             (converted across the analysis schema — the mov_ave* family
             AND pe / pe_codes / pe_pct / pe_pct_streaks / dividends /
             dividend_est / dividend_deliveries / margin_tech_stats /
             margin_changes, and stats.sec_importance_ranks. OTHER
             sec_type columns — stats.*, analysis_signals.*, live.* —
             KEEP TEXT (API-facing identity + filter columns); there the
             dict is the frame-only internal code, re-materialized at
             those write boundaries.)
  src_type   etf=0 index=1 stock=2 news=3 ai_daily=4
             (monitor.src_data_audit.src_type — which source dataset a
             coverage-audit row covers; 0..2 repeat the sec_type numbers
             + labels the audit column carried until 2026-11-28, news /
             ai_daily are the text datasets — never security classes)
  option_type    CALL=0 PUT=1 (stats.options_terms, analysis.options_* —
                 expiry_identity / skewness_stats / oi_stats /
                 iv_skew_stats / walls)
  ext_resource   http=0 llm=1 (monitor.external_resource_audit.
                 resource_type — the external request audit's family)
  ext_http_source  sse=0 szse=1 bse=2 cffex=3 csindex=4 cnindex=5
                 chinabond=6 shibor=7 huatai=8 eastmoney=9 cninfo=10
                 gov=11 pboc=12 zhihu=13 other=99
                 (external_resource_audit.sub_type when resource_type=0 —
                 the request host family, suffix-matched from the URL)
  ext_llm_provider zhipu=0 dummy=1 local=2 tencent=3 other=99
                 (external_resource_audit.
                 sub_type when resource_type=1 — the provider name;
                 dummy = the offline test double, never an audited
                 live provider; tencent = the Tencent TokenHub MaaS
                 gateway's chat surface — the default llm
                 secret_config row)
  analysis_cache_kind boost_derivation=0 (analysis_signals.
                 analysis_cache.kind — the generic intermediate-result
                 cache's tenant discriminator)
  roof_floor_method trendline=0 donchian=1 quantile=2 channel=3 boll=4
                 median=5 (analysis.mov_ave_spreads_roof_floor_estimates.
                 method — how a roof/floor level is quantitatively
                 estimated; median = the cross-method consensus row)
  rf_rebound_outcome no_rebound=0 never_retested=1 held=2 broken=3
                 unresolved=4 (analysis.mov_ave_spreads_roof_floor_
                 rebounds.outcome — the rebound-audit funnel of a
                 recorded extreme)
  research_logic growth=0 value=1 dividend=2 commodity=3 cyclical=4
                 defensive=5 quality=6 theme=7 other=99
                 (llm.llm_qa_by_research.logic_label — the dominant
                 investing logic a research-logic Q&A row classifies;
                 99 other = the fallback; first llm.* LLM-layer enum
                 converted, 2026-10-27)
  prompt_type   system=0 skills=1 plan=2 internal=3 tool=4
                 (llm.ai_prompts.prompt_type — the prompt row's role in
                 a deep-agent run: the standing system prompt / an
                 approach instruction the UI picker lists / a
                 generation-plan prompt / the agent's own machinery
                 prompt seeded from the Python constants / a tool
                 description seeded from the deep-agent tool classes'
                 DEFAULT_DESCRIPTION constants (static/ai_prompts/
                 10_tool_prompts.sql); second text.*
                 LLM-layer enum converted, 2026-10-29, internal added
                 2026-11-01, tool added 2026-11-02)
  kw_category_type  industry=0 market=1 broadmarket=2 skip=3 adj=4
                 adv=5 adv_noun=6 adv_verb=7
                 (static.keyword_maps.category_type — the seeded keyword →
                 category map's family: canonical-industry rows /
                 market-description rows / macro-theme rows / low-semantic
                 function words the search-index tokenization drops / the
                 grammatical modifier components (大幅/强势/高位/持续) that
                 compose with the market verbs — kept in token streams,
                 never extracted; 2026-11-01)
  kw_market    px_up=0 px_dn=1 sharp_up=2 sharp_dn=3 gap_up=4 gap_dn=5
               limit_up=6 limit_dn=7 rebound=8 pullback=9 vol_up=10
               vol_dn=11 divergence=12 bullish=13 bearish=14 volatile=15
               mood=16 position=17 break_up=18 break_dn=19
               (static.keyword_maps.category_code when category_type=
               market — the market-state description a keyword evidences;
               family-grouped code order: price direction, extremes, gaps,
               limits, recovery/retracement, participation, divergence,
               sentiment, crowd mood + positioning, level breaks.
               放量/缩量 carry the house participation-vs-own-MA
               semantics, never absolute yuan thresholds)
  kw_theme     economy=0 monetary=1 fiscal=2 trade=3 reform=4
               employment=5 environment=6 demographic=7 investment=8
               consumption_macro=9 prices=10 industrial_policy=11
               financial_stability=12 (static.keyword_maps.category_code
               when category_type=broadmarket — the macro-policy theme,
               which has no catalog industry; former JSON order preserved)
  kw_pos       noun=0 verb=1 noun_verb=2 function=3 (static.keyword_maps.
               parts_of_speech — the keyword's dominant lexical class;
               verb = predicates incl. adjectives, noun_verb = dual-class
               words like 回调/反弹 used as both, function = 虚词 — the
               skip rows' adverbs/conjunctions/particles/discourse markers)
  kw_language  zh=0 en=1 (static.keyword_maps.language — the keyword's
               language; the seed files default to zh, the English rows
               in statics/08_seed_english.sql carry en explicitly)
  news_type    news_article=0 financial_report=1 social_media=2 ai_digest=3
               other=99 (text.news_providers.news_type — the origin's
               media type; derived from source by the news_audit registry
               sync, 2026-11-21)
  provider_type prc_gov=0 social_media=1 ai_digest=2 web=3 other=99
               (text.news_providers.provider_type — the origin's provider
               family for the News page's provider menu; derived from
               source by the same sync, 2026-11-27)
  fin_dict_polarity negative=0 positive=1 both=2
               (static.fin_sentiment_dict.polarity — the CFSD 中文金融
               情感词典 word's polarity; 2 both = the 21 words the source
               lists in both sheets, seeded ONLY in the both slice,
               2026-11-21)
  news_scope_kind market_all=0 market_recap=1 industry=2
               (text.news_text_daily.scope_kind — 0 market_all = the one
               produced scope; 1-3 are legacy rows no longer produced
               since the 2026-12-12 reshape)
  news_source_class all=0 social=1 official=2 web=3
               (text.news_text_daily.source_class — which kind of source
               the day's mood is read from)
  news_topic_kind industry=0 market_state=1 theme=2
               (text.news_topic_presence.topic_kind — which family a
               news topic of the keyword-presence panel belongs to)
  news_trend_level none=0 elevated=1 burst=2 strong=3
               (text.news_topic_presence.trend_level — how far a topic's
               keyword presence rose above its own trailing baseline)
  news_image_state gate_other=0 text_ocr_done=1 chart_done=2
               ocr_unusable=3
               (text.news_images.is_ocr_done — the news image stage's
               settled outcome per DISTINCT image, sha256-keyed)

PENDING domains (vocabulary registered in label_dim and the mirrors, but
the target columns are STILL TEXT and the writers still emit strings —
do NOT use these codes in frames/SQL until the table + writer are
converted):
  skew_type   oi_moneyness=0 iv_smile=1 greek_delta=2 greek_gamma=3
              greek_vega=4 (options skew; live.options_intraday too)
  attribution_type equal=0 trading_amt=1 (industry attributions)
  trade_side  BUY=0 SELL=1 (strategy.trade_decision)

NOT converted (deliberate — see static.label_dim's header): industry_id /
sector_id / exchange (API-facing identity and filter columns; exchange
additionally blocked by a partition-key table), signal_type /
signal_sub_type (open family identifiers), scale_method
(reserved vocabulary), and the REMAINING llm.* LLM-layer enums
(research_logic 2026-10-27, prompt_type 2026-10-29 — the module mirror
below).

industry_id STAYS TEXT in the DB (API-facing identity and filter
column). For frame-only traffic use the INTERNAL codes below: attach
once as an int16 column, compute, then re-materialize the string at the
write boundary from the value you attached it from (a loop constant —
no per-row decode ever).
"""
from __future__ import annotations

import numpy as np

# ---------------------------------------------------------------------------
#  Label-code domains — mirror of static.label_dim (check_label_dim.py gates).
#  CONVERTED columns store these codes in the DB; the PENDING three
#  (skew_type / attribution_type / trade_side) are vocabulary
#  only — their columns are still TEXT until table + writers are converted.
# ---------------------------------------------------------------------------

REGIME_CODE: dict[str, int] = {"calm": 0, "hot": 1, "panic": 2, "quiet": 3,
                         "all": 4}  # 4 = the POOLED population (curves; and every ma_cross row since 2026-10-12 — the family is regime-free)
SIDE_CODE: dict[str, int] = {"top": 0, "bottom": 1, "flat": 2}
ACTION_CODE: dict[str, int] = {"buy": 0, "sell": 1, "wait": 2}  # 2 wait (renamed from no_action 2026-10-16) = a rule not trading yet — signal_rules' observational outcomes (the VRP-declined twin / the sample-starved cells)
# the DEBT panel's Policy Bound event classes (2026-12-13 density study,
# analysis.debt_policy_bound.event_rule — the episode-first hysteresis
# machine on the yield−policy spread rank): which rule class fired.
# band_entry_deep grades an entry that OPENS at the deep tier; deep_test
# is the context marker for a fresh deep press while ALREADY held
PB_RULE_CODE: dict[str, int] = {
    "band_entry": 0,       # BUY: the rank enters the top zone (episode-first)
    "band_entry_deep": 1,  # BUY: the entry opens at the deep tier (rank >= .95)
    "hyst_exit": 2,        # SELL: the hysteresis exit (rank falls to <= .60 while held)
    "deep_test": 3,        # BUY context: a fresh deep press while held (stance-neutral)
}
# the DEBT panel's Stock-Bond See-Saw event classes (2026-12-13 density
# study, analysis.debt_seesaw_signal.event_rule): the yield-high turn
# ladder + the driver's gated blow-off-floor rotation. The deep-floor
# SELL grade was measured OUT (−0.114% vs its parent's −0.180% under
# K=5 + the gate — the sub-tier adds no information; the event's own
# yield_dlo_bp carries the floor context)
SS_RULE_CODE: dict[str, int] = {
    "high_turn": 0,        # BUY: back inside the year band after >= 3 rows above its top-10%
    "high_turn_deep": 1,   # BUY grade: the ended streak was >= 5 rows above the top-5%
    "high_turn_120": 2,    # BUY: the same turn on the trailing-120 quarter band
    "blowoff_floor": 3,    # SELL: the driver blow-off episode-first (K=5) in the bottom-third zone, see-saw gate on
}
# the hindsight ORACLE tier's action vocabulary (2026-11-19,
# analysis.oracle_signals.action — DECOUPLED from the rule tier): the
# perfect-foresight decision per 5-trading-day unit. 2 no_action IS a
# decision (the forward path fluctuates or the longer-horizon extremum
# gate failed), never the rule tier's "not trading yet" wait
ORACLE_ACTION_CODE: dict[str, int] = {"buy": 0, "sell": 1, "no_action": 2}
# the NO-ACTION overlay tier's reason vocabulary (2026-11-18,
# analysis_signals.no_action_signals.reason_code — the day-level
# invalidation marks of engines/no_action, the sibling of the reject
# tier's negative cell means): why a FIRED POSITIVE day is marked
# "do NOT take this action here"
NO_ACTION_REASON_CODE: dict[str, int] = {
    "fatigue": 0,                # >= N distinct fired days of the (code, type, action) in the trailing window — chop
    "rsi_bandwalk_sell": 1,      # NO SELL: top-tail trigger mid-rise with an agreeing Kaufman guard (tops continue)
    "boll_squeeze_breakdown": 2, # NO BUY: -k breach out of a squeezed band (compression -> breakdown continues)
    "boll_bandwalk_sell": 3,     # NO SELL: +k breach riding an expanding band with a rising SMA20
    "ma_whipsaw": 4,             # NO BUY: reclaim inside a recent below->above flip chop
    "rebound_pe_deadzone": 5,    # NO BUY: capitulation trigger at middle PE (the barbell dead zone)
    "macd_chop": 6,              # NO BUY/SELL: noise-scale cross inside rapid alternation
    # 7-16: the QUIET-MARKET rules (2026-11-27, the per-family noise study)
    "rf_squeeze_break": 7,       # NO BUY: roof/floor break out of a compressed 20-row close range (false breakout)
    "rsi_squeeze_buy": 8,        # NO BUY: bottom-tail breach out of a compressed 60-row close range
    "mom_squeeze_buy": 9,        # NO BUY: bottom-tail log-return breach out of a compressed 20-row close range
    "rebound_squeeze_buy": 10,   # NO BUY: capitulation / reclaim trigger out of a compressed 20-row close range
    "crowd_squeeze_buy": 11,     # NO BUY: crowd trigger on an index in a compressed 20-row close range
    "rsi_quiet_sell": 12,        # NO SELL: top-tail breach in a volatility contraction (a drift, not a blow-off)
    "boll_quiet_sell": 13,       # NO SELL: +k band pierce in a volatility contraction
    "ma_quiet_sell": 14,         # NO SELL: failed-rally / washout sell in a volatility contraction
    "macd_quiet_sell": 15,       # NO SELL: cross-down in a volatility contraction
    "macd_tiny_cross": 16,       # NO BUY: cross-up whose |histogram| is a rounding-scale share of price
    "rsi_chop_sell": 17,         # NO SELL: top-tail breach in a range-bound market (low Kaufman efficiency — oscillation without net travel)
    "rebound_volcontr_buy": 18,  # NO BUY: capitulation trough-break in a volatility lull (rv20 contracted against rv60)
    "ma_orderly_bounce_buy": 19,  # NO BUY: MA reclaim cross that is the first bounce of an orderly decline (the bounce is early)
    "rf_floor_quiet_buy": 20,     # NO BUY: floor-side roof/floor break in a volatility contraction (a drift through the floor, not a washout)
    "mom_lone_buy": 21,           # NO BUY: a momentum bottom-tail breach that is the market's only one that day (no participation — an idiosyncratic dip)
    "mom_lone_sell": 22,          # NO SELL: a momentum top-tail breach that is the market's only one that day (an idiosyncratic pop)
    "rsi_lone_buy": 23,           # NO BUY: an RSI bottom-tail breach that is the market's only one that day (no participation)
    "crowd_lone_sell": 24,        # NO SELL: a crowd pile-in / euphoria sell that at most 3 indices fire that day (a one-name crowd reading)
    "ma_thin_turnover_buy": 25,   # NO BUY: a ma252_gap deep-gap trigger on thin turnover (day amount < 70% of its 252d turnover MA — no participants)
    "macd_panic_sell": 26,        # NO SELL: a cross-down inside the panic window (vol expanded vs rv60 AND a 60-row decline — the Daniel-Moskowitz state; MACD lags, the rebound harvests)
    "crowd_lone_washout_buy": 27,  # NO BUY: a tech-washout trigger that at most 5 indices fire that day (one pool's idiosyncratic hot-set collapse)
    "crowd_quiet_sell": 28,        # NO SELL: a tech-euphoria sell in a volatility contraction (rv20 below its trailing-year mean — a drift, not a blow-off)
}
# the code's own trend classification in force for a signal_rules cell
# (the PK member that makes rule_params per-PK — the same sub signal
# type measures asymmetric populations in different trends). Since
# 2026-10-15 classified off the RSI RE-ENTRY episodes (top/bottom stay
# the MA252-gap extremes): rise/fall = a Wilder-RSI10 zone episode
# alive through <= K out-of-band rows under the Kaufman net-change
# efficiency guard, with the DEEP-ANCHOR TURN (a
# deep RSI <=30/>=70 touch opens a 40-row window where the
# midline-50 re-cross with slope flips the trend); 5 unknown = neither
# (RSI mid-band / warmup). 4 = the POOLED stamp of the sparse
# non-trend-split families' rule rows (the regime 'all' precedent) —
# never a day state (the retired 'flat' day state went with the
# price-vs-MA60 rise/fall it belonged to)
TREND_CODE: dict[str, int] = {"top": 0, "bottom": 1, "rise": 2, "fall": 3,
                              "all": 4, "unknown": 5}
# the detection family (analysis_signals.signal_thresholds /
# history_signals / signal_curves — converted 2026-10-10; registry
# order = pipeline order). options_wall (3) / options_vix (4) RETIRED
# 2026-12-09 (the options signal families removed, user-directed) and
# RECLAIMED 2026-12-15 by the options -> underlying study's re-designed
# families (docs/options_to_underlying_signal_study_2026-12-15.md:
# options_wall = the OBSERVATIONAL strike-wall breach flags, never a
# trade; options_vix = the vol-index panic rules)
SIGNAL_TYPE_CODE: dict[str, int] = {
    "mov_rsi": 0, "bollinger": 1, "ma_cross": 2,
    "options_wall": 3, "options_vix": 4,
    "momentum": 5,
    "rf_break": 6, "hedge_pairs": 7,
    # hp_rsi (2026-10-18, the two-layer merge): the hedge_pairs
    # family's RSI-SOURCED ORCHESTRATION layer — the components'
    # existing Short-Term-Movs rsi signal rules (REAL mov_rsi rows,
    # type 0, at the market + leg codes) are the SOURCE, and the
    # hedge pairs layer orchestrates them into the portfolio rules
    # (hp_entry_legs_rsi / hp_exit_mkt_high / hp_catchup_rsi_hi)
    # stamped under THIS type at the pair codes; the pair-native
    # rules (harvest / stop / flip) stay under hedge_pairs 7
    "hp_rsi": 8,
    # rebound (2026-10-26, user-directed): the drop→rebound→resolution
    # family — the ma-spread rebound study's graduates as rule cells
    # (capitulation trough-break BUY, failed-reclaim exit-timing SELL,
    # full-reclaim continuation BUY; the PE-conditioned variant half
    # unlinked 2026-11-01 — the plain population only)
    "rebound": 9,
    # macd (2026-10-26): the classic MACD crossover family — the
    # typical EMA study's product (the classic 12/26/9 spans, ema12/
    # ema26 precomputed in tech_stats since the same day). MACD line
    # = ema12 - ema26 (computed in the family's fetch from the base
    # closes), signal line = its own EMA9, trigger = the signal-line
    # crossover (the classic MACD signal): cross-up BUY / cross-down
    # SELL (exit timing — the equity asymmetry).
    "macd": 10,
    # crowdedness (2026-11-16): the market crowdedness composite
    # (analysis.market_crowdedness, the nightly pool-level crowding
    # gauge) as rule cells on the INDEX itself — BUY below the pool's
    # own bottom crowding tail (the crowd washed out — reversion),
    # SELL above the top tail (exit timing); the crowdedness stats
    # are the assistant metric, the trade is the index.
    "crowdedness": 11,
    # volatility (2026-11-18): the realized-volatility panel
    # (analysis.volatility, the daily per-security vol build) as rule
    # cells — the LEVERAGE-EFFECT tails (realized-vol peaks cluster at
    # price troughs — "local top volatility signals local low price"):
    # spike BUY = a vol axis (hv_20 / ewma_vol) above its own trailing
    # top-q adaptive tail with price below its 5-rows-ago close (the
    # fear leg); crush SELL = below its bottom tail with price within
    # 2% of its trailing-60-row high (complacency at the top, exit
    # timing). Data-driven universe (the codes with vol rows — index
    # only for now, every index code since 2026-11-29).
    "volatility": 12,
    # news_wash (13) RETIRED 2026-11-22: the family was deleted (its
    # rows/labels); code 13 stays reserved.
    # debt_rf (14, 2026-12-03): ChinaBond yield-curve Roof/Floor
    # Trendlines rules (analysis.debt_roof_floor_lines + estimates;
    # house debt axiom: yield high = BUY, yield low = SELL).
    "debt_rf": 14,
    # the MONEY-FLOW families (15-18, 2026-12-07): the four
    # volume-weighted indicators the ma-spread pipeline materializes in
    # analysis.mov_ave_money_flow (its money_flow internal step), each
    # its OWN signal type so the Short-Term Movs pick strip can disable
    # the ones a security's source cannot compute (no turnover -> all
    # four; close + turnover only -> cmf and ad, whose whole content is
    # the close's position inside the day's range). vwap = the
    # Volume-Weighted Average Price (rolling 20/60-day + month-anchored),
    # mfi = the Money Flow Index (the volume-weighted RSI), cmf = the
    # Chaikin Money Flow, ad = the Accumulation/Distribution line.
    "vwap": 15,
    "mfi": 16,
    "cmf": 17,
    "ad": 18,
    # seesaw (19, 2026-12-07): the Stock-Bond See-Saw (股债跷跷板)
    # family — the flight-to-quality wash as standalone cells: the
    # index in its own RSI bottom-tail capitulation (the mov_rsi bar
    # machinery) while the code's OWN see-saw gauge is ON (the rolling
    # corr of its daily return with the 10Y CGB yield change above the
    # gauge bar — the analysis.debt_stock_bond_seesaw /
    # hedge-pairs-DEBT definition). ALL-BUY (the blow-off sell measured
    # negative twice); at-least tail populations; index-only universe.
    # The reverse direction (equity -> bond) lives in the debt scope of
    # Short-Term Movs (analysis.debt_seesaw_signal).
    "seesaw": 19,
    # custom (20, 2026-12-10 as 'simple', renamed 2026-12-12): the CUSTOM rules tier — a lightweight
    # signal family with its OWN table pair (analysis_signals.custom_rules
    # + custom_signals, modelled on the signal tier's signal_rules +
    # history_signals), fired AS DEFINED (no trend/regime cells, no
    # measured gate/pooled verdict — the evidence is informational). NOT
    # in the SIGNAL_FAMILY_ENTRIES registry: its own module
    # analysis.analysis_signals.custom (the valuation/risks tier shape),
    # its own page /analysis/signals/custom. First rule: open_close_gap.
    "custom": 20,
}
# the family config grid (analysis_signals.signal_thresholds /
# history_signals / signal_curves — converted 2026-10-11).
# ALLOCATION: SERIES codes 0.. identify the CURVE cell (family +
# window + kind for ma_cross) — signal_curves.signal_sub_type;
# THRESHOLD codes = (series + 1) * 100 + width ordinal identify the
# emitted bar — signal_thresholds / history_signals. The two tables
# join on code // 100 - 1 == series. Labels are the exact sub_type
# strings the writers previously stored; the SINGLE-WIDTH retest
# kinds (one bar) USE THE SERIES CODE ITSELF as their threshold
# code (label_dim is UNIQUE(domain, label) — the label cannot
# carry two codes; join: code < 100 ? code : code // 100 - 1).
SIGNAL_SUB_TYPE_SERIES: dict[str, int] = {
    "rsi3": 0,
    "rsi6": 1,
    "rsi10": 2,
    "rsi14": 3,
    "rsi20": 4,
    "rsi60": 5,
    "boll5": 6,
    "boll20": 7,
    "boll60": 8,
    "ma20_cross": 9,
    "ma60_cross": 10,
    "ma20_retest": 11,
    "ma60_retest": 12,
    "ma120_deep": 13,
    "ma252_deep": 14,
    "ma20_ecross": 15,
    "ma60_ecross": 16,
    "ma20_eretest": 17,
    "ma60_eretest": 18,
    "ma120_edeep": 19,
    "ma252_edeep": 20,
    "ma20_gap": 21,
    "ma60_gap": 22,
    "ma120_gap": 23,
    "ma252_gap": 24,
    "ma20_egap": 25,
    "ma60_egap": 26,
    "ma120_egap": 27,
    "ma252_egap": 28,
    # ow_* / ovix_* (2026-10-12..13) RETIRED 2026-12-09 with the
    # options signal families (series codes 40-43 stay reserved; the
    # RECLAIMED type codes 3/4 use the NEW threshold blocks 6700+ /
    # 6800+)
    # momentum (2026-10-15): the five lookback axes of the log-return
    # momentum family — mom5/mom20 the FIXED 5/20d anchors,
    # momshort/mommid/momlong the VOL-ADAPTIVE lookbacks of
    # analysis.mov_ave_momentum (thresholds only, no curve rows)
    "mom5": 50,
    "mom20": 51,
    "momshort": 52,
    "mommid": 53,
    "momlong": 54,
}
SIGNAL_SUB_TYPE_THRESHOLD: dict[str, int] = {
    "rsi3_1pct": 100,
    "rsi3_2pct": 101,
    "rsi3_3pct": 102,
    "rsi6_1pct": 200,
    "rsi6_2pct": 201,
    "rsi6_3pct": 202,
    "rsi6_5pct": 204,
    "rsi6_10pct": 209,
    "rsi10_1pct": 300,
    "rsi10_2pct": 301,
    "rsi10_3pct": 302,
    "rsi10_5pct": 304,
    "rsi10_10pct": 309,
    # the Wilder failure-swing pattern subs (2026-11-19, the RSI canon
    # study's graduate — rsi14 +1.78% / rsi10 +2.14% pooled on the
    # tail3 episode population, hit 73-75%): just past the tail-ordinal
    # decade, within the window's century block
    "rsi10_fswing": 310,
    "rsi14_1pct": 400,
    "rsi14_2pct": 401,
    "rsi14_3pct": 402,
    "rsi14_5pct": 404,
    "rsi14_10pct": 409,
    "rsi14_fswing": 410,
    "rsi20_1pct": 500,
    "rsi20_2pct": 501,
    "rsi20_3pct": 502,
    "rsi60_1pct": 600,
    "rsi60_2pct": 601,
    "rsi60_3pct": 602,
    "boll5_2std": 700,
    "boll5_2p5std": 701,
    "boll5_3std": 702,
    "boll20_2std": 800,
    "boll20_2p5std": 801,
    "boll20_3std": 802,
    "boll60_2std": 900,
    "boll60_2p5std": 901,
    "boll60_3std": 902,
    "ma20_s11": 1000,
    "ma20_s21": 1001,
    "ma20_s42": 1002,
    "ma60_s11": 1100,
    "ma60_s21": 1101,
    "ma60_s42": 1102,
    "ma20_retest": 11,
    "ma60_retest": 12,
    "ma120_d8pct": 1400,
    "ma120_d12pct": 1401,
    "ma252_d8pct": 1500,
    "ma252_d12pct": 1501,
    "ma20_es11": 1600,
    "ma20_es21": 1601,
    "ma20_es42": 1602,
    "ma60_es11": 1700,
    "ma60_es21": 1701,
    "ma60_es42": 1702,
    "ma20_x1pct": 3000,
    "ma20_x2pct": 3001,
    "ma20_x3pct": 3002,
    "ma60_x1pct": 3100,
    "ma60_x2pct": 3101,
    "ma60_x3pct": 3102,
    "ma20_ex1pct": 3200,
    "ma20_ex2pct": 3201,
    "ma20_ex3pct": 3202,
    "ma60_ex1pct": 3300,
    "ma60_ex2pct": 3301,
    "ma60_ex3pct": 3302,
    "ma20_eretest": 17,
    "ma60_eretest": 18,
    "ma120_ed8pct": 2000,
    "ma120_ed12pct": 2001,
    "ma252_ed8pct": 2100,
    "ma252_ed12pct": 2101,
    "ma20_g3pct": 2200,
    "ma20_g5pct": 2201,
    "ma20_g8pct": 2202,
    "ma60_g3pct": 2300,
    "ma60_g5pct": 2301,
    "ma60_g8pct": 2302,
    "ma120_g3pct": 2400,
    "ma120_g5pct": 2401,
    "ma120_g8pct": 2402,
    "ma252_g3pct": 2500,
    "ma252_g5pct": 2501,
    "ma252_g8pct": 2502,
    "ma20_eg3pct": 2600,
    "ma20_eg5pct": 2601,
    "ma20_eg8pct": 2602,
    "ma60_eg3pct": 2700,
    "ma60_eg5pct": 2701,
    "ma60_eg8pct": 2702,
    "ma120_eg3pct": 2800,
    "ma120_eg5pct": 2801,
    "ma120_eg8pct": 2802,
    "ma252_eg3pct": 2900,
    "ma252_eg5pct": 2901,
    "ma252_eg8pct": 2902,
    # ow_* / ovix_* (2026-10-12..19) RETIRED 2026-12-09 with the
    # options signal families (threshold codes 4100-4307 / 4400 stay
    # reserved; the RECLAIMED type codes 3/4 use the NEW blocks
    # 6700+ / 6800+ below)
    # momentum (2026-10-15): the log-return momentum family — THRESHOLD
    # codes (series + 1) * 100 + tail ordinal at 5100..5502 — the
    # nested 1/2/3% tail carve of the axis's own trailing-5y
    # (1260-row, the 2026-12-15 lookback cap) log-return
    # ln(1+momentum) quantile
    "mom5_1pct": 5100,
    "mom5_2pct": 5101,
    "mom5_3pct": 5102,
    "mom20_1pct": 5200,
    "mom20_2pct": 5201,
    "mom20_3pct": 5202,
    "momshort_1pct": 5300,
    "momshort_2pct": 5301,
    "momshort_3pct": 5302,
    "mommid_1pct": 5400,
    "mommid_2pct": 5401,
    "mommid_3pct": 5402,
    "momlong_1pct": 5500,
    "momlong_2pct": 5501,
    "momlong_3pct": 5502,
    # rf_break (2026-10-16): the roof/floor breakout family — the close
    # beyond the PRIOR day's roof/floor level
    # (analysis.mov_ave_spreads_roof_floor_estimates) per window x
    # method; roof BUY (the significant-high continuation), floor SELL
    # (the breakdown exit); each day claims at its deepest breached
    # window. Plain labels = the donchian method (window extremes,
    # method 1); _med_ = the median consensus of the five estimate
    # methods (method 5)
    "rf60_roof": 5600,
    "rf120_roof": 5601,
    "rf252_roof": 5602,
    "rf504_roof": 5603,
    "rf60_floor": 5610,
    "rf120_floor": 5611,
    "rf252_floor": 5612,
    "rf504_floor": 5613,
    "rf60_med_roof": 5620,
    "rf120_med_roof": 5621,
    "rf252_med_roof": 5622,
    "rf504_med_roof": 5623,
    "rf60_med_floor": 5630,
    "rf120_med_floor": 5631,
    "rf252_med_floor": 5632,
    "rf504_med_floor": 5633,
    # rf_break deep tiers (2026-10-26, the depth-split study's
    # graduates): the DEEP breach legs as their own sub types —
    # roof_deep BUY (the depth-gated continuation: > the k bar beyond
    # the prior day's roof, ~2x the catch-all's forward blend) and
    # floor_deep BUY (the capitulation V-bottom: > the k bar below the
    # prior day's floor — the falling knife REVERSES at depth, the
    # study's reversed leg). Bars self-adaptive per cell from the
    # config grids (the ma_cross gdepth precedent)
    "rf60_roof_deep": 5640,
    "rf120_roof_deep": 5641,
    "rf252_roof_deep": 5642,
    "rf504_roof_deep": 5643,
    "rf60_floor_deep": 5650,
    "rf120_floor_deep": 5651,
    "rf252_floor_deep": 5652,
    "rf504_floor_deep": 5653,
    "rf60_med_roof_deep": 5660,
    "rf120_med_roof_deep": 5661,
    "rf252_med_roof_deep": 5662,
    "rf504_med_roof_deep": 5663,
    "rf60_med_floor_deep": 5670,
    "rf120_med_floor_deep": 5671,
    "rf252_med_floor_deep": 5672,
    "rf504_med_floor_deep": 5673,
    # rf_break floor bounce (2026-10-26, the gap study's graduate):
    # the close breaks the prior day's MEDIAN consensus floor while
    # the DONCHIAN wick floor still holds below it — the
    # consensus-broken / wick-intact bounce BUY, cross-method (one
    # population per window, t 3.0-4.5 at all four windows). The same
    # day's legacy cleanup RETIRED the catch-all roof-buy / floor-sell
    # sub types 5600-5633 above (decode-only vocabulary now)
    "rf60_floor_bounce": 5680,
    "rf120_floor_bounce": 5681,
    "rf252_floor_bounce": 5682,
    "rf504_floor_bounce": 5683,
    # ma_cross breadth additions (2026-10-16): the market-level breadth
    # rules — the Zweig 10d-EMA thrust (BUY) + the 9:1 up/down days
    "ma_breadth_thrust": 5700,
    "ma_9to1_up": 5701,
    "ma_9to1_dn": 5702,
    # hedge_pairs (2026-10-18, block 5800+): the discoveries of the
    # long–long anti-correlated pair study — entry = broad-market
    # drawdown gate x both legs' σ-depth (dd{5,10}% x z{1,2}, the
    # nested deepest-claim carving); harvest = the staged volatility-
    # harvest exits (|ratio z| >= 1.5/2 sells the relatively-high leg;
    # the laggard reaching its own z >= 1/2 sells the second leg);
    # stops = the beta stop (market >= 20/30% below its 252d high) +
    # the hedge-regime break (offset corr >= 0 within 60d of a
    # <= -0.30 reading); regime_flip = the observational hedgeable
    # turn-on (offset corr <= -0.30 episode first day, ungated buy).
    # The 2026-10-21 dedup (same-semantics subs collapse to the one
    # most semantic): 5800-5809 + hp_regime_flip (5811) retired here,
    # and hp_harvest_z15/z20 (5804/5805) merged into hp_harvest
    # (5823) — the z bar is a run_cells candidate, not an identity
    # (labels stay registered)
    "hp_entry_dd5_z1": 5800,
    "hp_entry_dd5_z2": 5801,
    "hp_entry_dd10_z1": 5802,
    "hp_entry_dd10_z2": 5803,
    "hp_harvest_z15": 5804,
    "hp_harvest_z20": 5805,
    "hp_catchup_z1": 5806,
    "hp_catchup_z2": 5807,
    "hp_stop_mkt_dd20": 5808,
    "hp_stop_mkt_dd30": 5809,
    "hp_stop_regime": 5810,
    "hp_regime_flip": 5811,
    # the 2026-10-18 market-decoupling rework: hp_entry_legs_rsi
    # replaces the four dd x z entries (the market-drawdown gate made
    # every pair fire the SAME action on the SAME crash dates) — both
    # legs' OWN Short-Term-Movs capitulation signal (Wilder RSI14
    # below its per-leg adaptive percentile tail) paired within ~5
    # traded days, roughly nearby never exact-date; hp_catchup_rsi_hi
    # replaces the MA20-z catch-ups — the laggard's own RSI high-tail
    # breach. The dd entries (5800-5803), MA20-z catch-ups (5806/07)
    # and beta stops (5808/09) are RETIRED (labels stay registered)
    "hp_entry_legs_rsi": 5812,
    "hp_catchup_rsi_hi": 5813,
    # the market-exhaustion composite SELL (the vocabulary-split pass,
    # 2026-10-18: the broad market's own short-term-movs HIGH-tail
    # signal coordinated at the PORTFOLIO level — the highs
    # counterpart of the entry's market-lows coordination; the
    # per-code component rules are REAL mov_rsi rows, signal_type 0)
    "hp_exit_mkt_high": 5814,
    # the 2026-10-19 more-triggers graduates (docs/
    # hedge_pairs_more_triggers_study_2026-10-19.md): the rf washout
    # entries (both legs' W-day Donchian-floor breakdown witnesses
    # alive within 5 pair-days — each window its OWN population, the
    # rf_break no-carve precedent; the _mkt twin adds the market's
    # RSI 3pct capitulation witness, the RSI trio's structural
    # cousin), the deep hedgeable turn-on (offset corr's first day
    # <= -0.50 — regime_flip's deep trading anchor; the grid measured
    # -0.40 flat / -0.50 the bar / -0.60 weaker), and the catch-up
    # ENTRY (the weak leg closing back above its own MA60 — the
    # reclaim mirror of the catch-up sell; MA20 measured worse on
    # both lenses). The 2026-10-21 dedup retired the per-window trio
    # hp_entry_wash{60,120,252} (5815-5817) — the W window is a
    # run_cells candidate, not an identity (labels stay registered;
    # rows purged by the next --force run)
    "hp_entry_wash60": 5815,
    "hp_entry_wash120": 5816,
    "hp_entry_wash252": 5817,
    "hp_entry_wash120_mkt": 5818,
    "hp_entry_rho50": 5819,
    "hp_entry_catchup_reclaim60": 5820,
    # the 2026-10-20 spread-rotation study's portfolio-first graduates
    # (docs/hedge_pairs_spread_rotation_study_2026-10-20.md): the
    # MOMENTUM TILT — the harvest's opposite buy/sell pair. The study
    # measured divergence (|ratio z| >= k) as CONTINUATION, not
    # reversion: the strong leg keeps outperforming (+0.37..+0.55%
    # fwd across the k grid) and shifting the book toward it is the
    # only tilt that improved BOTH lenses (drawdown +0.16..+0.90pp on
    # 62-67% of events). The proposed mean-reversion rotation (sell
    # rich + buy cheap) measured NEGATIVE under every criterion
    # (per-open -1.24% t=-3.96; no stop rule rescued it) — these two
    # carry the direction the evidence endorsed. Two labels, one per
    # action leg (the portfolio fragments' per-sub merge keys):
    # hp_mom_strong BUYs the strong leg (response px_strong),
    # hp_mom_lag SELLs the laggard (response px_lag, the exit-timing
    # bar); the k grid {1.5, 2.0, 2.5} is the run_cells candidate set.
    "hp_mom_strong": 5821,
    "hp_mom_lag": 5822,
    # the 2026-10-21 dedup's merged harvest (the z15/z20 pair's ONE
    # most-semantic survivor — the |ratio z| candidate grid rides
    # bar_def.ratio_z, per-cell winner picks the bar)
    "hp_harvest": 5823,
    # the 2026-10-21 dedup's merged washout entry (the per-window
    # trio's ONE most-semantic survivor — the W window candidate grid
    # rides bar_def.window, per-cell winner picks it; the recorded
    # value is the fetch's combined washdepth gauge, the deepest
    # alive witness's window)
    "hp_entry_wash": 5824,
    # the 2026-10-23 more-triggers graduates II (docs/
    # portfolio_more_triggers_study_2026-10-23.md): the coordination
    # WIDENING subs — every member a SOURCED cell on >= 2 codes (the
    # member-action invariant holds at two; all pooled t >= 6.8,
    # year-majority positive): hp_entry_rsi_legs = both legs' RSI
    # capitulation, MARKET-FREE (the trio without its rarest
    # conjunct); hp_entry_wash_rsi = ONE leg's Donchian-floor
    # breakdown + the OTHER leg's RSI-3pct witness;
    # hp_entry_wash_mkt1 = ONE leg's floor breakdown + the market's
    # RSI-3pct witness. The tail/window grids ride bar_def (run_cells
    # candidates); the coordinated SELL side measured OUT (both legs'
    # RSI exhaustion is sign-aligned NEGATIVE — tops continue).
    "hp_entry_rsi_legs": 5825,
    "hp_entry_wash_rsi": 5826,
    "hp_entry_wash_mkt1": 5827,
    # the fresh typical-solution trio (2026-10-24, user-directed "most
    # typical negative correlation two curve and one broadmarket,
    # typical and simple"): hp_entry_trio = ALL THREE curves (both
    # offset-opposite legs + the broad market 000300) in their own RSI
    # capitulation tails the same day — the co-wash BUY of the
    # inverse-vol long-long pair (the ONE shipped sub type); the
    # blow-off mirror is the MEASURED asymmetry check in the engine
    # (measured thin — coordinated tops CONTINUE; rows discarded), so
    # hp_exit_trio stays the check's registered vocabulary with no
    # writer. The tail grid rides bar_def (the run_cells candidate
    # convention).
    "hp_entry_trio": 5828,
    "hp_exit_trio": 5829,
    # the SIMPLIFIED portfolio's witness vocabulary (2026-10-24,
    # user-directed: the triggered portfolio signal SETS its cell-level
    # member records itself — no sourcing from the mov_rsi tier):
    # hp_rsi_witness was the per-curve witness record's label inside
    # portfolio_history_signals.member_signals — PAYLOAD VOCABULARY
    # ONLY, no rule rows carry it (each witness = a curve's deepest
    # alive RSI-tail breach run start, at its own day). 2026-10-25
    # (user-directed "diff legs or roles should have diff sub types"):
    # the per-ROLE labels supersede it for new rows — market / leg A /
    # leg B each their own sub type; 5830 stays for old-history decode
    "hp_rsi_witness": 5830,
    "hp_rsi_witness_mkt": 5831,
    "hp_rsi_witness_leg_a": 5832,
    "hp_rsi_witness_leg_b": 5833,
    # the SPREAD one-buy-one-sell sub (2026-10-25, user-directed "one
    # buy one sell by the spread between two negative corr curves,
    # disregarding the benchmark curve"; study temp_scripts/
    # spread_pair_study.py): hp_entry_spread = the pair's long-short
    # SPREAD curve (w_a*r_a - w_b*r_b compounded, the fetch's own
    # lagged inverse-vol weights, NO market curve) in its own Wilder-
    # RSI(14/10) bottom tail vs its own adaptive percentile bar — the
    # classic pairs CONVERGENCE trade: BUY the laggard leg A, SELL the
    # leader leg B (response axis = the spread value's forward blend).
    # The study's measured record: the RAW population is negative
    # (pooled -0.08..-0.17% every window x tail — the 2026-10-20
    # ratio-z negative reproduces on the RSI axis), the edge lives in
    # the per-pair winners (25/48 pairs, pooled +0.55% t=4.70 hit 61%
    # 5/6 yrs — the rules-era self-adaptive cell mode verbatim); the
    # top-tail CONTINUATION (buy the leader, +0.46% t=6.15 6/6 yrs) is
    # the honest positive recorded for a future sub. hp_exit_spread =
    # the TOP-TAIL EXIT, SHIPPED 2026-10-25 evening (user-directed
    # "2024-04-18 can also be a good event date to pick" — the showcase
    # pair's rotation blow-off): the spread at its RSI EXHAUSTION tail,
    # SELL the leader leg A / BUY the laggard leg B (exit timing,
    # never pooled-gated); per-year floor policy: 44 winners / 850
    # events, pooled +0.20% t=3.41 6/6 yrs (study spread_peryear_
    # study.py).
    "hp_entry_spread": 5834,
    "hp_exit_spread": 5837,
    # the spread event's per-ROLE witness records (the 2026-10-25
    # per-role precedent): the bought leg (leg A, the laggard) and the
    # sold leg (leg B, the leader) each carry their own payload label —
    # each leg's own RSI vs its own tail bar at the event day, its
    # role-direction depth linking the portfolio confidence. Payload
    # vocabulary only, no rule rows behind them.
    "hp_spread_buy_leg": 5835,
    "hp_spread_sell_leg": 5836,
    # the DEBT mode (2026-11-29, user-directed "in Hedge Pairs signals,
    # set up a new mode debt"; the rule became the pair's TWO legs the
    # same day, user-directed "refactor the rule that there should be
    # two legs" + "restudy for bond yield what proper tech trend to use
    # rather than rsi10 which is for stock"): a broad-market index in
    # its own RSI capitulation tail while its ChinaBond yield leg
    # (config HP_DEBT_YIELD_LEGS) is RALLYING — the yield at or below kσ
    # under its trailing 20-row mean (the bond-native trend gauge that
    # replaced the stock RSI on the price image); the index is bought
    # with the yield leg as the hedge (response = the index leg's
    # forward blend). Study: temp_scripts/hp_debt_leg_trend_study_
    # 2026-11-29.py (+1.52% blend20 while the yield leg rallies at 2σ
    # vs the single-leg wash's +0.14%; −1.34% while it sells off).
    # SINCE 2026-11-30 (user-directed "2026-10-16 should have no signal
    # … if approach to all year low, should consider sell … on low
    # yield consider sell, high yield consider buy") the wash fires
    # only under the LEVEL VETO (the yield more than 10 → 5bp above its
    # trailing-year low — the bond not at its all-year high) and the
    # SEE-SAW ON (the 120-row corr of the index's return with the
    # yield's change > 0); the rally became rungs 2/1.5/1σ with NONE
    # the loosest at-least rung. Study: temp_scripts/
    # hp_debt_level_seesaw_study_2026-11-30.py (kept +2.25% / hit 68%
    # vs the removed events' +0.25%).
    "hp_debt_wash": 5838,
    # the yield leg's WITNESS record on a debt wash event (payload
    # vocabulary only, no rule rows behind it): the leg's yield-level z
    # against its trailing 20-row mean vs the event's rally rung (at or
    # below the bar on a rally rung; context on the none rung) + the two
    # regime readings (its bp above the trailing-year low, the pair's
    # see-saw corr)
    "hp_debt_witness_yield": 5839,
    # hp_debt_yield_high (2026-11-30, "high yield → buy"): the DEBT
    # mode's BUY-the-bond rule — the yield leg turns back BELOW its
    # trailing-year (252-row) 95th-percentile band high after ≥ 5 rows
    # above it (the bond at its all-year LOW price turning up); the
    # response is the bond leg's own forward blend. Study (unselected):
    # the turn +0.204% blend20 / hit 88% vs the break day's −0.08% and
    # the bond's +0.10% unconditional (hp_debt_rules_replay2_
    # 2026-11-30.py section 4)
    "hp_debt_yield_high": 5840,
    # the yield leg's WITNESS record on a hp_debt_yield_high event
    # (payload vocabulary only): the LEVEL turn — the yield back below
    # its year-high band after the HIGH streak (the leg BOUGHT)
    "hp_debt_witness_level": 5841,
    # hp_debt_blowoff (2026-12-02, user-directed "try both direction
    # that for now only anchor debt curve sell only, also add buy as
    # well, also do opposite for index curve"): the DEBT mode's
    # blow-off MIRROR of the wash — SELL the index at its RSI blow-off
    # TOP tail within the ANCHOR WINDOW of a yield-SPIKE signal class
    # (a selloff rung — the yield at or above +zσ over its trailing
    # 20-row mean — or the recently-LOW level-RSI entry, NONE the
    # loosest at-least rung), under the MIRRORED LEVEL VETO (the yield
    # more than 10 → 5bp BELOW its trailing-year high — the yield
    # pressing its year high is the turn rule's territory) and the same
    # SEE-SAW ON; the bond leg's stance by the SAME recent-high
    # determination (BOUGHT at the selloff events — the axiom's
    # cheap-bond side, "add buy as well"); the response the index leg's
    # own forward blend
    "hp_debt_blowoff": 5842,
    # the REBOUND family (2026-10-26, user-directed — the ma-spread
    # rebound study's graduates, temp_scripts/ma_spread_rebound_study.py
    # + docs/ma_spread_rebound_study_2026-10-26.md): the causal
    # drop→rebound→resolution episodes per the anchor window W (the
    # PE-conditioned variant half unlinked 2026-11-01 — the plain
    # population only).
    #   capit  BUY  the CAPITULATION trough-break (the further-drop
    #          resolution; the study's strongest fwd20 population after
    #          big drops — PE barbell: cheap strongest +6.6% fwd20,
    #          rich delayed-but-real by 60d, middle dead);
    #   fail   SELL the FAILED RECLAIM (rollover with the recovery
    #          ratio in [0.90, 1.0) — the stall just below the last
    #          high, the refined further-drop population, exit timing
    #          for longs; works only outside cheap PE);
    #   reclaim BUY the FULL RECLAIM (close above the prior high — the
    #          next rebound measures the strongest, the study's H2
    #          graduate; a mid/rich-PE phenomenon).
    "rebound_capit_60": 5900,
    "rebound_capit_252": 5901,
    "rebound_fail_60": 5902,
    "rebound_fail_252": 5903,
    "rebound_reclaim_60": 5904,
    "rebound_reclaim_252": 5905,
    # the MACD family (2026-10-26, the typical-EMA study's product):
    # the classic signal-line crossover sub types over the classic
    # 12/26/9 spans — macd_cross_up BUY (the bullish crossover, the
    # momentum turn) / macd_cross_dn SELL (the bearish crossover, the
    # exit-timing mirror — the equity asymmetry)
    "macd_cross_up": 6000,
    "macd_cross_dn": 6001,
    # the CROWDEDNESS family (2026-11-16, block 6120+ — the v3
    # recent-extreme inventory; the v2 long-percentile tail block
    # 6100-6111 retired the same day, its rows purged with the v3
    # --force rebuild): {hot set}_{axis}_{state} over the TWO HOT-SET
    # BASES x the two score axes x the two states — roll_* the
    # DAILY-ROLLING hot set (re-ranked every date), year_* the
    # THIS-YEAR pinned hot set (the date's own calendar year's frozen
    # roster, chained across years); within each base _score_* the RAW
    # composite, _ma5_* its ONLINE read.
    #   drain  BUY   the crowd at its trailing 60-row LOW while the
    #               index ROSE over its own trailing 10 rows — the
    #               crowd drained while price rose: the move is not
    #               overcrowded;
    #   pilein SELL  the crowd at its trailing 60-row HIGH while the
    #               index FELL — distribution churn in a decline,
    #               exit timing.
    "crowd_roll_score_drain": 6120,
    "crowd_roll_score_pilein": 6121,
    "crowd_roll_ma5_drain": 6122,
    "crowd_roll_ma5_pilein": 6123,
    "crowd_year_score_drain": 6124,
    "crowd_year_score_pilein": 6125,
    "crowd_year_ma5_drain": 6126,
    "crowd_year_ma5_pilein": 6127,
    # the v4 additions (2026-11-16, the user-named turning dates the v3
    # states missed — see the seed file comment): drain_floor = the
    # crowd at its trailing-250-row bottom while the index ticks up
    # (loose gate: only a negative mean rejected); tech_washout = the
    # hot set under water (the falling-knife capitulation catch);
    # tech_euphoria / _div = the blow-off stretch (+ the price/crowd
    # divergence) — exit timing.
    "crowd_roll_score_drain_floor": 6128,
    "crowd_year_score_drain_floor": 6129,
    "crowd_tech_washout": 6130,
    "crowd_tech_euphoria": 6131,
    "crowd_tech_euphoria_div": 6132,
    # the VOLATILITY family (2026-11-18): the (axis × nested tail
    # pct) grid of the realized-vol leverage-effect family, both
    # actions per sub type — the spike BUY (vol above its own
    # adaptive top tail + the price fear leg) and the crush SELL (vol
    # below its bottom tail at the trailing-high stretch — exit
    # timing). hv20 = the 20-row close-to-close realized vol, ewma =
    # the RiskMetrics fast vol (λ=0.94). The FIRST grid (6200-6205,
    # all-history 2520d top-{1,2,3}% tails) retired the same day it
    # shipped — degenerate on the panel's ~7y history (000001: only
    # the 2024-10 mega-cluster breached, 4 events where ~2 dozen
    # local spikes are visible); decode-only now (the first build's
    # perf snapshots decode through it). The LOCAL grid (6210+)
    # trades the trailing-252d quantiles {5,10,15,20}% (the panel's
    # own pct_rank_252 convention; study
    # temp_scripts/vol_spike_count_study.py).
    "hv20_1pct": 6200,
    "hv20_2pct": 6201,
    "hv20_3pct": 6202,
    "ewma_1pct": 6203,
    "ewma_2pct": 6204,
    "ewma_3pct": 6205,
    "hv20_5pct": 6210,
    "hv20_10pct": 6211,
    "hv20_15pct": 6212,
    "hv20_20pct": 6213,
    "ewma_5pct": 6214,
    "ewma_10pct": 6215,
    "ewma_15pct": 6216,
    "ewma_20pct": 6217,
    # the NEWS_WASH block (6220-6235) RETIRED 2026-11-22: the family
    # was deleted and its labels deleted; the block stays reserved.
    # debt_rf (2026-12-03, block 6300+): ChinaBond yield-curve
    # Roof/Floor Trendlines signal sub-types (yield high = BUY, yield
    # low = SELL): 60d OLS channel rejection/bounce, 60d channel 85%/15%
    # zone entry, and 120d anchor trendline rejection/bounce.
    "debt_rf_reject": 6300,
    "debt_rf_touch": 6301,
    "debt_rf_trendline_reject": 6302,
    # the MONEY-FLOW families (2026-12-07, block 6400+; value source
    # analysis.mov_ave_money_flow). vwap 6400-6404: the close crossing
    # the rolling 20-day / the month-anchored VWAP, the close k
    # sigma-band beyond the rolling VWAP, the pullback that tags a
    # rising VWAP and closes back above it (BUY), its mirror rally
    # into a falling VWAP that stalls (SELL). mfi 6410-6422: the Money
    # Flow Index below/above its own trailing per-code quantile tail
    # (W in {14, 10} x tails {1,2,3,5}%), the Wilder failure swing on
    # the MFI (BUY), the MFI-vs-price divergence. cmf 6430-6431: the
    # CMF(20) crossing a +/- buffer band, the CMF-vs-price divergence.
    # ad 6440-6442: the A/D-line-vs-price divergence, the Chaikin
    # oscillator's zero-line cross, the A/D trend against the price
    # trend (accumulation / distribution).
    "vwap20_cross": 6400,
    "vwapmo_cross": 6401,
    "vwap20_stretch": 6402,
    "vwap20_bounce": 6403,
    "vwap20_reject": 6404,
    "mfi14_1pct": 6410,
    "mfi14_2pct": 6411,
    "mfi14_3pct": 6412,
    "mfi14_5pct": 6413,
    "mfi10_1pct": 6414,
    "mfi10_2pct": 6415,
    "mfi10_3pct": 6416,
    "mfi10_5pct": 6417,
    "mfi14_fswing": 6420,
    "mfi10_fswing": 6421,
    "mfi14_div": 6422,
    "cmf20_cross": 6430,
    "cmf20_div": 6431,
    "ad_div": 6440,
    "ad_osc_cross": 6441,
    "ad_mismatch": 6442,
    # seesaw 6500-6507 (2026-12-07): the Stock-Bond See-Saw family's
    # sub types — ss{w}_{p}pct = the RSI(w) bottom-p% wash (the mov_rsi
    # bar machinery) gated by the code's own see-saw gauge (the rolling
    # corr of its daily return with the 10Y CGB yield change) — w in
    # {10, 14}, p in {1, 2, 3, 5}. ALL-BUY; at-least tail populations
    # (no nested carve — the hedge-trio precedent for monotone
    # per-tail conditions).
    "ss10_1pct": 6500,
    "ss10_2pct": 6501,
    "ss10_3pct": 6502,
    "ss10_5pct": 6503,
    "ss14_1pct": 6504,
    "ss14_2pct": 6505,
    "ss14_3pct": 6506,
    "ss14_5pct": 6507,
    # custom 6600+ (2026-12-10): the CUSTOM rules tier's sub types.
    # open_close_gap = the open-close-gap rule v3 — the day's GAP = its
    # move in σ units on EITHER gauge (open-to-close |close-open| or
    # close-to-close |close-prev|, each vs its own trailing 255-row
    # std, shifted 1); the day's gap READING is the larger. BUY on a
    # quiet day (gap < 0.6σ, both gauges) closing a ≥5-traded-day
    # stretch with ≥60% down-gap days (a DOWN move > 0.6σ on either
    # gauge) containing a displacement (≥1 day >1.25σ or ≥2 days >1σ,
    # either gauge, direction-neutral); the cutoff = that most recent
    # stretch's first day; SELL the exact mirror on up-gap days (exit
    # timing). One sub type, both sides — the action column
    # distinguishes (the bollinger pattern).
    "open_close_gap": 6600,
    # ema6_slope_gap (2026-12-11 as ma5_slope_gap; EMA6 + rename
    # 2026-12-12, user-directed "update to EMA6, and correct naming as
    # well to EMA6, and there is existing EMA6 in analysis so do not
    # duplicate calculation"): the custom tier's second rule — the
    # narrow-gap fade of a consistent EMA6 trend stretch. The PREV
    # stretch (>= EMA6_SLOPE_STRETCH_DAYS consecutive traded days,
    # ending the day BEFORE the trigger) of CONSISTENT EMA6 slope sign
    # (EMA6 = the PRECOMPUTED stats.*_tech_stats.ema6 — span 6, the
    # recursive EMA whose recent days carry exponentially heavier
    # weight, read never recomputed, the macd family's value-source
    # precedent; was an SMA5 at the first build, an in-engine EMA5 for
    # one day; slope = EMA6 vs its prior-row value — every
    # daily slope the same sign); the trigger day's gap reading (the
    # SAME shared gauge the open_close_gap rule reads — the larger of
    # open-to-close and close-to-close, each vs its own trailing
    # 255-row std, shifted 1) is NARROW: < EMA6_GAP_BAR (0.4σ, both
    # gauges quiet). slope > 0 (a rising-EMA6 stretch) → SELL (exit
    # timing); slope < 0 (a falling-EMA6 stretch) → BUY (reversal).
    # One fire per stretch episode (the first narrow-gap day inside
    # each consecutive qualifying run — the open_close_gap episode
    # convention); the cutoff = the stretch's first day. One sub type,
    # both sides — the action column distinguishes.
    "ema6_slope_gap": 6601,
    # ema6_slope_deacceleration (2026-12-12 as the SELL-ONLY
    # 'ema6_slope_drop'; RENAMED + given the BUY MIRROR the same day,
    # user-directed "rename EMA6 Slope Drop to EMA6 Slope
    # Deacceleration, then mirror Sell for EMA6 Slope Deacceleration
    # to implement for Buy as well"; the turn sub rule 6602
    # 'ema6_slope_turn' REMOVED the same day): the custom tier's THIRD
    # rule. The SAME shared EMA6 machinery (EMA6 = the precomputed
    # tech_stats ema6, read never recomputed; slope = EMA6 vs its
    # prior-row value) with a different TRIGGER: the PREV stretch is
    # the last >= 2 consecutive traded days whose EMA6 slope sat on
    # ONE side of its own trailing 255-row average (the mean of the
    # PRIOR window's slopes, min 60, shifted 1 — the day's own slope
    # never enters its own average) — all HIGHER (an above-average
    # climb, the sell side) or all LOWER (a below-average decline, the
    # buy side), ending the day BEFORE the trigger; the day's gap
    # reading (the SAME shared gauge the open_close_gap rule reads —
    # the larger of open-to-close and close-to-close, each vs its own
    # trailing 255-row std, shifted 1) is BIG: > 1.0σ
    # (EMA6_DEACC_GAP_BAR — the rule fires BEYOND the bar, unlike the
    # two gap rules' quiet/narrow fires under theirs), AND the day is
    # a REAL DEACCELERATION of its stretch's side: the curvature (the
    # slope's own one-row change) turned AGAINST it beyond a
    # 0.002%-of-close noise floor — NEGATIVE on the above-average
    # climb (the rollover → SELL, exit timing; user-directed "do not
    # sell if curve is accelerating, or almost unchange, i.e.,
    # curvature changes signs"), POSITIVE on the below-average decline
    # (the fall deaccelerating → BUY, reversal). Every qualifying day
    # fires (fired as defined — a second big day inside the same
    # above/below-average run fires again); the cutoff = the
    # above/below-average stretch's first day; the recorded signal is
    # the trigger day's gap in σ units vs reference 1.0 (excess
    # POSITIVE — the fires sit beyond the bar). One sub type, both
    # sides — the action column distinguishes.
    "ema6_slope_deacceleration": 6603,
    # no_jump (2026-12-13, user-directed "add a new family 'no jump',
    # that is no action of sell nor buy if close to close has a large
    # gap"): the custom tier's FOURTH rule and its NO-ACTION one. The
    # CLOSE gauge alone: the day's close-to-close gap |close − prev
    # close| vs its own trailing 510-row (2-year) std (min 60, shifted
    # 1 — the day never sets its own bar) reads beyond 4.5σ (NO_JUMP_BAR)
    # = a JUMP day, which records BOTH sides at the fixed NEGATIVE
    # confidence −150bp: NO BUY and NO SELL — neither buy nor sell on a
    # jump day (advice against the action, never the inverse action),
    # direction-neutral — an up jump and a down jump alike; every
    # qualifying day fires. THE BAR was set by a 2-year audit
    # (2024-12-11..2026-12-11 over the three nightly scopes; the record
    # rides every rule row's rule_params.audit — config.NO_JUMP_AUDIT):
    # the SMALLEST bar whose jump days stay within 3% of the measurable
    # days in every scope AND whose NEXT jump day comes within 5 traded
    # rows at least twice as often as on the other days (the proof that
    # the extremes cluster: at 4.5σ 37.0% vs a 7.5% base pooled, ≥ ×3.5
    # in every scope-year). THE EX-RIGHTS GUARD: the stock series the
    # tier reads is unadjusted, so a close-to-close move the board's
    # daily limit cannot produce (a bonus-share ex-date, a relisting) is
    # NO reading — neither a jump day nor inside the trailing σ. The
    # cutoff = the code's PREVIOUS jump day
    # (itself at the first jump), stretch_days the traded rows since it,
    # side_share the jump-day density of that spacing; the recorded
    # signal is the jump day's close gap in σ units vs reference 4.5
    # (excess POSITIVE — the fires sit beyond the bar). One sub type,
    # both sides — the action column distinguishes.
    "no_jump": 6604,
    # no-action 6605..6609 (2026-12-13, user-directed "about no jump in
    # custom analysis signals, study and add history 5d or more day ema
    # and ohlc and close to close gap as prior knowledge to make no
    # action decision, such as already observed large rise/falls in
    # earlier days, also study to improve the no action rules to
    # increase more actions; also study only what usually no action
    # rules should be, then implement as sub signal rules in custom
    # signals"): the custom tier's ONE-SIDED no-action rules. The prior
    # knowledge on a jump day (the earlier days' EMA6 move over the
    # prior 5 rows, the day's turnover vs its own prior-252-row mean,
    # the ETF breadth — the share of the universe jumping the same way)
    # decides the side: each fires its ONE declined side at the fixed
    # NEGATIVE confidence −150bp where that action measured a loss on
    # >= 5 of six lenses (row mean / row hit / date-equal mean / the
    # <= 2022 and >= 2023 halves / >= 2/3 of the years) and leaves the
    # other side free; no_jump (6604) keeps the direction-neutral
    # remainder. 6605 no_capitulation_sell: NO SELL on the DOWN jump
    # that reverts (index: light turnover < 1.6x or EMA6 <= -4% over
    # the prior 5 rows; stock: after such a fall; etf: a joined down
    # jump, or a lone one without a large rise). 6606 no_breakout_sell:
    # NO SELL on the UP jump that continues (index: under the 3x
    # volume-climax bar; stock: any; etf: a joined up jump not landing
    # on an observed large rise). 6607 no_climax_buy: NO BUY on an
    # index up jump on a volume climax (>= 3x its own normal amount).
    # 6608 no_lone_jump_buy: NO BUY on an ETF jump the market did not
    # join (< 5% of the universe the same way) — an up jump, or a down
    # jump after an observed large rise. 6609 no_panic_sell: the usual
    # rule BEYOND the jump day — NO SELL on an ETF NON-jump day whose
    # close sits >= 3% below its EMA6 (the panic-sell state). Each one
    # declined side — the action column carries it.
    "no_capitulation_sell": 6605,
    "no_breakout_sell": 6606,
    "no_climax_buy": 6607,
    "no_lone_jump_buy": 6608,
    "no_panic_sell": 6609,
    # conflict no-action 6610..6611 (2026-12-16, user-directed
    # "investigate strategy singleton custom no action, there are only a
    # few no action signals, study more to populate more no action; ok
    # to add compounding to study signal combination; study existing no
    # action rules to understand general purposes of the no action which
    # should be to avoid buy/sell with already missed opportunities"):
    # the custom tier's CONFLICT no-action rules — the COMPOUNDING
    # CANCEL lens as a mark. On a day a POSITIVE custom rule fired (the
    # run's own open_close_gap / ema6_slope_gap /
    # ema6_slope_deacceleration fires), an OPPOSITE-side REGULAR-family
    # signal (analysis_signals.history_signals, confidence >= 0) fired
    # the SAME day on the same security; each rule blocks the action the
    # custom rule fired at the fixed NEGATIVE confidence −150bp — the
    # marked cohorts fail their own side's gate everywhere, the kept
    # populations measure positive. 6610 no_conflict_buy: NO BUY on a
    # custom BUY fire the day a regular SELL signal fired (a top-tail
    # day wearing the reversal's costume — the rebound is already gone;
    # index −39bp date-equal on 5 of 6 lenses, etf −40 / 6 of 6, stock
    # −60 / 6 of 6). 6611 no_conflict_sell: NO SELL on a custom SELL
    # fire the day a regular BUY signal fired (a washout day — the
    # exit's top is behind it; index −39bp date-equal 6 of 6, etf −85
    # t −12.8, stock −128 t −12.1). The same-side co-fire is the
    # CONFIRMATION control (never a mark); the lateness states (extreme
    # age, prev-window distance, day chase, self recency) measured out.
    "no_conflict_buy": 6610,
    "no_conflict_sell": 6611,
    # options_vix 6700+ (2026-12-15, the options -> underlying study,
    # docs/options_to_underlying_signal_study_2026-12-15.md; bars
    # LOOSENED 2026-12-16 user-directed "loosen the options rules to
    # populate more signals", the measured sweep
    # temp_scripts/options_compound_study/p5_loosen{,b}.out.txt): the
    # vol-index (VIX-style, analysis.options_vol_index) panic rules on
    # the UNDERLYING. 6700 ovix_atr_vol (BUY): the day move <= -1.5 x
    # its ATR20 WITH a vol response (the 5-session vol change > +10%)
    # — the only rule whose options leg is proven by a same-event
    # price-only twin; 6701 ovix_spike (BUY): the 5-session vol change
    # >= +20% gated by realized vol not depressed (rv_20's trailing-20
    # z > -0.5); 6702 ovix_zlo (SELL, exit timing): the stored
    # vol_z_20 < -1.5 (the vol collapse); 6703 ovix_panic_peak (BUY):
    # the vol index above its prior 120-session max x 1.02 with the
    # vol change > +10% and the close below its 5-sessions-ago close
    "ovix_atr_vol": 6700,
    "ovix_spike": 6701,
    "ovix_zlo": 6702,
    "ovix_panic_peak": 6703,
    # 6704 ovix_euphoria_peak (2026-12-16, user-directed "on vix peak
    # must consider buy or sell if underlying observed significant rise
    # or fall" — the peak's SELL flag, the panic peak's mirror): the vol
    # index above its prior 120-session max x 1.02 with the 5-session
    # vol change > +10% and the close ABOVE its level 5 options sessions
    # ago — OBSERVATIONAL wait rows (the standalone SELL measured out:
    # index euphoria events -9.12%/event as a sell, hit 0%) whose value
    # is the consider-sell flag on the chart and a sell-side WINDOW
    # PARTNER of the compounding pass (compounding.config
    # OBSERVATION_SIDE; never a twin bearer)
    "ovix_euphoria_peak": 6704,
    # options_wall 6800+ (2026-12-15, the same study): the strike-wall
    # breaches — the close crossing the largest near-term (<= 45 DTE)
    # open-interest strike (analysis.options_wall_gex_stats) — as
    # OBSERVATIONAL wait rows: no wall event clears the bar in any
    # split (the breach reads ~0 on the house blend), so the family
    # records the context flags and never trades. 6800 ow_put_breach:
    # the close crosses BELOW the put wall; 6801 ow_call_breach: the
    # close crosses ABOVE the call wall. 6802+ (2026-12-17, the
    # options_wall rule-design study
    # docs/options_wall_rules_study_2026-12-17.md — user-approved
    # trading promotion for rules that clear the house bar): 6802
    # ow_exit_flush_low is the study's ONE TRADING graduate — the
    # OI-mass corridor's EXIT_LOW day graded FLUSH (options_bands
    # exit_class, dev_z >= 1.5) is the capitulation snap-back: 15 index
    # events +1.64% blend 73% hit t 2.34, both halves positive, 5d
    # +1.68 / 20d +4.39 / 60d +5.78, all fall-trend, while the NOISE
    # twin continues (-0.90% t -2.34); 6803 ow_exit_noise_low is that
    # NOISE twin as an OBSERVATIONAL wait row (the continuation flag,
    # sell-side window partner; the effect mean-reverts by 60d); 6804
    # ow_put_reclaim / 6805 ow_call_relose complete the breach
    # lifecycle (the close back inside the wall after a breach) as
    # wait rows — the put reclaim reads +0.24% 5/7 years on the index
    # (below the t bar, inverted on the 1.5-year ETF sample)
    "ow_put_breach": 6800,
    "ow_call_breach": 6801,
    "ow_exit_flush_low": 6802,
    "ow_exit_noise_low": 6803,
    "ow_put_reclaim": 6804,
    "ow_call_relose": 6805,
    # no-action 7000+ (2026-12-13, user-directed "migrate them out to
    # as independent sub signal type rules ... follow the same set up
    # logic as a proper rule as typical buy/sell signals but it is for
    # no action with negative confidence score"): the INVALIDATION
    # rules of engines/no_action as their OWN signal_sub_type under the
    # family they invalidate (signal_type stays the family). Code =
    # 7000 + the retired no_action_reason code (the overlay table's
    # reason vocabulary — analysis_signals.no_action_signals retired
    # with the migration); only the ACTIVE rules of
    # NO_ACTION_ACTIVE_RULES carry codes; the declined buy/sell side
    # rides the row's action + the NEGATIVE confidence (the ✕-crossed
    # NO BUY / NO SELL conventions). 7019 stays reserved for the
    # implemented-but-inactive ma_orderly_bounce_buy.
    "rf_squeeze_break": 7007,
    "rsi_squeeze_buy": 7008,
    "mom_squeeze_buy": 7009,
    "rebound_squeeze_buy": 7010,
    "crowd_squeeze_buy": 7011,
    "rsi_quiet_sell": 7012,
    "boll_quiet_sell": 7013,
    "ma_quiet_sell": 7014,
    "macd_quiet_sell": 7015,
    "macd_tiny_cross": 7016,
    "rsi_chop_sell": 7017,
    "rebound_volcontr_buy": 7018,
    "rf_floor_quiet_buy": 7020,
    "mom_lone_buy": 7021,
    "mom_lone_sell": 7022,
    "rsi_lone_buy": 7023,
    "crowd_lone_sell": 7024,
    "ma_thin_turnover_buy": 7025,
    "macd_panic_sell": 7026,
    "crowd_lone_washout_buy": 7027,
    "crowd_quiet_sell": 7028,
}
SIGNAL_SUB_TYPE_CODE: dict[str, int] = {
    **SIGNAL_SUB_TYPE_SERIES, **SIGNAL_SUB_TYPE_THRESHOLD,
}
# the ACTIVE no-action rules' name -> their own signal_sub_type code
# (the focused view the engines + the live active-set exclusion read;
# a subset of SIGNAL_SUB_TYPE_CODE above — the 7000+ block)
NO_ACTION_SUB_TYPE_CODE: dict[str, int] = {
    name: SIGNAL_SUB_TYPE_CODE[name]
    for name in (
        "rf_squeeze_break", "rsi_squeeze_buy", "mom_squeeze_buy",
        "rebound_squeeze_buy", "crowd_squeeze_buy", "rsi_quiet_sell",
        "boll_quiet_sell", "ma_quiet_sell", "macd_quiet_sell",
        "macd_tiny_cross", "rsi_chop_sell", "rebound_volcontr_buy",
        "rf_floor_quiet_buy", "mom_lone_buy", "mom_lone_sell",
        "rsi_lone_buy", "crowd_lone_sell", "ma_thin_turnover_buy",
        "macd_panic_sell", "crowd_lone_washout_buy", "crowd_quiet_sell",
    )
}
WEIGHTING_CODE: dict[str, int] = {"equal": 0, "amt": 1}
PAIR_GRAIN_CODE: dict[str, int] = {"index": 0, "industry": 1}
RANK_SIDE_CODE: dict[str, int] = {"HYPE": 0, "DRAIN": 1}
# The daily pct-change distribution bucket of
# analysis.industry_stock_change_dist (the Stock Attribution audit).
# Bucket k = [edge[k-1], edge[k]) over the 11 edges below (percent);
# code order is SEMANTIC (most-negative tail -> most-positive tail) and
# doubles as the presentation order; pct_change == 0 falls in bucket 6.
STOCK_CHANGE_BUCKET_EDGES: tuple[float, ...] = (
    -17.5, -12.5, -7.5, -5.0, -2.5, 0.0, 2.5, 5.0, 7.5, 12.5, 17.5,
)
STOCK_CHANGE_BUCKET_CODE: dict[str, int] = {
    "<-17.5%": 0,
    "-17.5~-12.5%": 1,
    "-12.5~-7.5%": 2,
    "-7.5~-5%": 3,
    "-5~-2.5%": 4,
    "-2.5~0%": 5,
    "0~2.5%": 6,
    "2.5~5%": 7,
    "5~7.5%": 8,
    "7.5~12.5%": 9,
    "12.5~17.5%": 10,
    ">=17.5%": 11,
}
POOL_SIZE_CODE: dict[str, int] = {"small": 0, "mid": 1, "large": 2, "all": 3}
# Which member universe a stats.industry_basic_stats row aggregates —
# stats.industry_basic_stats.aggregation_src (2026-12-18). Code order is
# semantic index -> etf -> stock -> all (union code last, like pool_size);
# the aggregation_src = 3 row is the blended composite every existing
# consumer reads. Margin Trends' category all/etf/stock = codes 3/1/2.
AGGREGATION_SRC_CODE: dict[str, int] = {"index": 0, "etf": 1, "stock": 2, "all": 3}
PX_SPEED_CODE: dict[str, int] = {
    "sharp_dn": 0, "slow_dn": 1, "flat": 2, "slow_up": 3, "sharp_up": 4,
}
VOL_STATE_CODE: dict[str, int] = {"shrink": 0, "normal": 1, "heavy": 2}
# The MA-spread gap verdict — analysis.mov_ave_spreads_detail
# {price_vs_ma,ma5_vs_ma}{W}_verdict: the day's gap sitting in its own
# trailing-252d percentile tails (top/bottom decile = stretched).
SPREAD_VERDICT_CODE: dict[str, int] = {
    "stretched_low": 0, "neutral": 1, "stretched_high": 2,
}
# The five-leg MA-chain alignment verdict —
# analysis.mov_ave_spreads_detail.alignment_state: all five legs
# (close>ma5>ma20>ma60>ma120>ma252) positive = bullish 多头排列, all
# negative = bearish 空头排列, anything between = mixed 纠缠.
MA_ALIGNMENT_CODE: dict[str, int] = {
    "bearish": 0, "mixed": 1, "bullish": 2,
}
# WHICH of the OHLCV inputs a daily bar's SOURCE carries —
# analysis.mov_ave_money_flow.input_mode (the money_flow step stamps
# every row; the Short-Term Movs pick strip disables the money-flow
# indicators a security cannot compute). Code order = most complete
# first: high/low count as published only when real (not the
# synthesized is_ohl_estimated rows, where high = low = close); volume
# is the house trading_amount (成交额), present when > 0.
OHLCV_INPUT_CODE: dict[str, int] = {
    "ohlcv": 0, "close_volume": 1, "ohlc_only": 2, "close_only": 3,
}
# The VALUATION TYPE an analysis_signals.valuation / analysis_signals.valuation_rules row
# carries (2026-12-06, the Signals Valuation page — its TYPE pick): WHICH
# valuation measure the curve / the rule reads. 0 pe = raw PE (equity
# scopes etf/index/stock/industry), 1 spread_treasury = credit yield minus
# the same-tenor treasury (bp; cgb has no rows — spread to its own curve
# is degenerate), 2 spread_policy = yield minus the OMO policy step rate
# (bp), 3 pe_ratio = the PE ratio vs the SSE Composite benchmark
# (2026-12-07; analysis.pe_ratio imported verbatim, the equity scopes'
# second metric), 4 equity_bond_premium = the equity-bond premium 股债性价比
# (2026-12-07; the earnings yield 100/PE minus the 10Y CGB yield cb_10y in
# bp — HIGH = equities cheap vs bonds; the equity scopes' third metric),
# 5 bond_equity_premium = the reverse premium 债股性价比 (2026-12-07; the
# ChinaBond series' raw yield minus the SSE Composite's earnings yield in
# bp — HIGH = the bond cheap vs equities; the debt scope's third metric).
VALUATION_TYPE_CODE: dict[str, int] = {
    "pe": 0, "spread_treasury": 1, "spread_policy": 2, "pe_ratio": 3,
    "equity_bond_premium": 4, "bond_equity_premium": 5,
}
# The VALUATION SUB TYPE of an analysis_signals.valuation_rules /
# analysis_signals.valuation_performance row (2026-12-06): WHICH RULE under the
# valuation type — one rule = one valuation curve. 0 level = the type's
# raw level curve, no parameter.
VALUATION_SUB_TYPE_CODE: dict[str, int] = {"level": 0}
# The FORECAST HORIZON of an analysis_signals.valuation_performance snapshot
# (2026-12-06, the Signals Valuation page's evaluation): over how many
# rows after an entry the forward high / low are measured — 252 / 504 /
# 756 / 1260 rows (the 252-rows-a-year convention) = 1y / 2y / 3y / 5y.
VALUATION_HORIZON_CODE: dict[str, int] = {
    "1y": 0, "2y": 1, "3y": 2, "5y": 3,
}
# The VALUATION SIDE of the entries an analysis_signals.valuation_performance
# snapshot measures (2026-12-06: valuation does not trigger buy/sell —
# a rule's reading carries sides). cheap = the outer zone of the
# own-history rank at the rule's cheap end (PE: the low end; a spread:
# the HIGH end), expensive = the outer zone at the other end.
VALUATION_SIDE_CODE: dict[str, int] = {"cheap": 0, "expensive": 1}
# The VALUATION TARGET of an analysis_signals.valuation_performance snapshot
# (2026-12-07, user-directed "add another dim for underlying curve"):
# WHICH curve the forward high / low are measured on. 0 curve = the
# rule's own valuation curve (the PE level, a spread level); 1
# underlying = the security's UNDERLYING movement curve, no benchmark
# (the price chain / composite level on equity, the raw yield on debt —
# never the PE itself, never the spread offset re-applied).
VALUATION_TARGET_CODE: dict[str, int] = {"curve": 0, "underlying": 1}
# The RISK TYPE an analysis_signals.risk / analysis_signals.risk_rules row
# carries (2026-12-08, the Signals Risks page — the Valuation page's
# structural twin; its TYPE pick): WHICH risk measure the curve / the rule
# reads. 0 margin = the MARGIN (融资) LEVERAGE RISK — the security's margin
# financing balance 融资余额 (the stock of leveraged longs, the ui.margin.trends
# house reading), imported verbatim from the margins analytics (the
# stats.*_liquidity_margin rz_balance, the analysis.margin_index_series
# index curve, the analysis.margin_industry_stats stock+ETF sum), in yuan.
# v1 carried the margin type only; 2026-12-12 adds 1 roof_floor_gap —
# the Roof/Floor Gaps position (imported from the MA-Spread page's
# Roof/Floor Gaps read: the close's position inside its trailing
# 252-session roof/floor close range, the two gap lines folded into
# one bounded gauge; the etf / index / stock scopes).
RISK_TYPE_CODE: dict[str, int] = {
    "margin": 0,
    "roof_floor_gap": 1,
    # 2 trend (2026-12-16, user-directed "study and implement the
    # trending in continuous kernel for the top 20% percentile"): the
    # TREND-STRUCTURE type — the risk reading of the security's own
    # price-trend leg (analysis.trend_days). Sub type 10 leg_monotone =
    # the leg's Kaufman-efficiency monotonicity — the continuous
    # kernel's trending dim's curve (the equity scopes, the scopes
    # analysis.trend_days classifies).
    "trend": 2,
}
# The RISK SUB TYPE of an analysis_signals.risk_rules /
# analysis_signals.risk_performance row — and (since 2026-12-12,
# user-directed "under the Roof/Floor Gaps implement another sub type
# for slope, keep the current range position") a PK member of
# analysis_signals.risk itself: the curve grain IS the rule grain, one
# row per (code, sec_type, date, risk_type, risk_sub_type), each sub
# type its own curve + own-history rank. WHICH RULE under the risk
# type: 0 balance = the margin type's raw balance-level curve, no
# parameter; 6..9 the roof_floor_gap type's close-in-range POSITION
# curves, one per day range (2026-12-13, user-directed "for Roof/Floor
# Gaps · range position, also split to 60d, 120d, 252d and 504d to map
# Roof/Floor Gaps · slope" — the single-window `range_position` = code
# 1 retired with the split, its rows purged and rebuilt at the new
# codes) — where the close sits inside THAT window's roof/floor close
# range in percent 0..100 (0 = the window floor, 100 = the window
# roof); 2..5 the roof_floor_gap type's SIGNED SLOPE gauges, one per
# day range (2026-12-12, user-directed "the since extreme should have
# multiple days, e.g., 60d, 120d, 252d, 2y, etc, should build as in
# diff sub type rules per day range") — the pace off the ACTIVE
# extreme of that window's roof/floor range (climbing off the floor in
# its upper half, falling off the roof in its lower half — in % per
# session). BOTH day-range families' codes ascend by window and map
# 1:1: 60d / 120d / 252d / 504d (2y), no parameter.
RISK_SUB_TYPE_CODE: dict[str, int] = {
    "balance": 0,
    # 1 exchange_mean (2026-12-17, user-directed "add mean value of two
    # exchanges' margin curve in every industry 2nd plot"): the
    # margin type's MARKET-WIDE MEAN curve — the arithmetic mean of the
    # two venues' official rz_balance totals on the dates BOTH publish,
    # as its EMA6 + own-history rank. It rides NO rule row: it is the
    # industry margin charts' reference overlay (the 2nd plot) and the
    # continuous kernel's market-wide risk dim's curve, stored under
    # the exchange scope's 'MEAN' code.
    "exchange_mean": 1,
    "slope_60d": 2,
    "slope_120d": 3,
    "slope_252d": 4,
    "slope_504d": 5,
    "range_position_60d": 6,
    "range_position_120d": 7,
    "range_position_252d": 8,
    "range_position_504d": 9,
    # 10 leg_monotone (2026-12-16, the trend type's only sub type): the
    # CURRENT rise/fall leg's Kaufman-efficiency monotonicity so far —
    # |move from the leg's open| / sum|day moves| in (0, 1], read on the
    # leg's 3rd day on (a 1-2-day leg is trivially perfect); rows only
    # on leg days, own-history rank 756 / min 252.
    "leg_monotone": 10,
}
# The FORECAST HORIZON of an analysis_signals.risk_performance run
# (the valuation evaluation's twin): over how many rows after an entry
# the forward high / low are measured — 252 / 504 / 756 / 1260 rows
# (the 252-rows-a-year convention) = 1y / 2y / 3y / 5y.
RISK_HORIZON_CODE: dict[str, int] = {"1y": 0, "2y": 1, "3y": 2, "5y": 3}
# The RISK SIDE of the entries an analysis_signals.risk_performance run
# measures (risk does not trigger buy/sell — a rule's reading carries
# sides; user-directed 2026-12-11 "in analysis signals risks, the side is
# only named high/low" — the side vocabulary is the generic positional
# pair, the rule's own reading says what each end means). high = the
# outer zone of the own-history rank at the curve's HIGH end (the margin
# balance: the leveraged side — a heavy balance is leveraged), low = the
# outer zone at the LOW end (the deleveraged side).
RISK_SIDE_CODE: dict[str, int] = {"high": 0, "low": 1}
# The RISK TARGET of an analysis_signals.risk_performance run: WHICH
# curve the forward high / low are measured on. 0 curve = the rule's own
# risk curve (the margin balance level); 1 underlying = the security's
# UNDERLYING movement curve, no benchmark (the price chain / composite
# level — never the balance itself).
RISK_TARGET_CODE: dict[str, int] = {"curve": 0, "underlying": 1}
# The TREND REGIME TYPE of an analysis_signals.trend_regimes_rules row
# (2026-12-14, the Trends & Regimes page's type pick — day signal meta
# importing existing DB tables as underlying with no duplicate
# computation; the tier renamed from 'metadata' 2026-12-16):
#   0 trend_regimes      = price trend (analysis.trend_days) + market regime
#                          (stats.market_regimes);
#   1 ma_chain_alignment = five-leg MA-chain alignment
#                          (analysis.mov_ave_spreads_detail).
TREND_REGIME_TYPE_CODE: dict[str, int] = {
    "trend_regimes": 0,
    "ma_chain_alignment": 1,
}
# The TREND REGIME SUB TYPE of an analysis_signals.trend_regimes_rules row
# — WHICH RULE under the trend-regime type (one rule = one underlying
# day-meta store):
#   0 trend     = price trend classification (analysis.trend_days);
#   1 regime    = volatility/volume market regime (stats.market_regimes);
#   2 alignment = five-leg MA-chain alignment
#                 (analysis.mov_ave_spreads_detail).
TREND_REGIME_SUB_TYPE_CODE: dict[str, int] = {
    "trend": 0,
    "regime": 1,
    "alignment": 2,
}
# The ohlc_gaps pattern vocabulary — the day's classified OHLC shape.
# The DB column (analysis.mov_ave_spreads_detail_ohlc_gaps.pattern) is
# deliberately TEXT, NOT a label_dim domain (the label-map-only TEXT
# store class), so this is a PLAIN python-side vocabulary — mapped to
# int8 codes at the fetch boundary; never registered in LABEL_MAPS.
PATTERN_CODE: dict[str, int] = {
    "spike_fade": 0,        # 冲高回落 (top-decile upper wick)
    "flush_recover": 1,     # 探底回升 (top-decile lower wick)
    "gap_up_advance": 2,    # 高开高走
    "gap_up_decline": 3,    # 高开低走
    "gap_down_advance": 4,  # 低开高走
    "gap_down_decline": 5,  # 低开低走
    "neutral": 6,           # |gap_open| inside the deadband
}
# The frame encoding for "the axis store has no row for this day" —
# never a valid code (the code vocabularies are 0-based dense); the
# boost reads it as the NEUTRAL 0 edge.
AXIS_MISSING = -1
BOARD_CODE: dict[str, int] = {"MAIN": 0, "STAR": 1, "GEM": 2, "BSE": 3}
# stats.sec_issuers.type + stats.sec_holders.type +
# stats.sec_holder_positions.holder_type — the issuer/holder entity class.
# 7-9 extend the issuer-registry vocabulary to the HOLDER domain
# (builds.financial_report holder lists): fund = a pooled product as
# printed in a holder list (基金产品 / 资管计划 / 信托计划 / 年金), state =
# central-state institutions (汇金/证金/社保基金/财政部-style), individual
# = natural persons. The HOLDER-domain assignment is the verdict of
# database/sec_statics/holder_type_rules.json — the class of whoever OWNS
# the account (never assigned in Python).
SEC_OWNER_TYPE_CODE: dict[str, int] = {
    "fund_manager": 0, "broker": 1, "asset_manager": 2, "insurance": 3,
    "bank": 4, "company": 5, "other": 6,
    "fund": 7, "state": 8, "individual": 9,
}
# stats.sec_holders.sub_type + stats.sec_holder_positions.sub_type — the
# STATE-OWNED refinement of the holder class, selected by the parent
# sec_owner_type (the ext_resource/ext_http_source parent-selection
# pattern): state_<business> = the entity is state-owned at that
# business class (国有法人 nature, or a central-state institution name
# for the fund/platform shapes). NULL = not state-owned / unclassified.
# Code order mirrors the parent business types (individual/other have no
# state form — no codes for them).
SEC_OWNER_SUB_TYPE_CODE: dict[str, int] = {
    "state_fund": 0, "state_insurance": 1, "state_bank": 2,
    "state_broker": 3, "state_fund_manager": 4, "state_asset_manager": 5,
    "state_company": 6,
}
# stats.sec_holder_positions.list_type — WHICH top-N holder list a
# position row comes from (a stock report can carry both shareholder
# lists; an ETF report carries fund_holder)
HOLDER_LIST_TYPE_CODE: dict[str, int] = {
    "shareholder_full": 0, "shareholder_float": 1, "fund_holder": 2,
}
# stats.stock_report_dividends.kind — WHICH dividend fact about a
# distribution year a report row states (builds.financial_report over
# the SZSE stock report markdown)
STOCK_REPORT_DIVIDEND_KIND_CODE: dict[str, int] = {
    "plan": 0, "implementation": 1, "annual_summary": 2,
}
OPTION_TYPE_CODE: dict[str, int] = {"CALL": 0, "PUT": 1}
SKEW_TYPE_CODE: dict[str, int] = {
    "oi_moneyness": 0, "iv_smile": 1, "greek_delta": 2, "greek_gamma": 3,
    "greek_vega": 4,
}
CONTRACT_TYPE_CODE: dict[str, int] = {"index": 0, "bond": 1}
# stats.macro_identity.macro_type — the macro daily family's instrument
# type (SGE Au99.99 / COMEX GC → gold; SGE Ag99.99 / COMEX SI → silver;
# NYMEX NG → nat_gas, NYMEX CL → crude_oil; Binance BTC/ETH → btc/eth).
# Its parent group rides MACRO_ASSET_CLASS_CODE.
MACRO_TYPE_CODE: dict[str, int] = {
    "gold": 0, "silver": 1, "nat_gas": 2, "crude_oil": 3, "btc": 4, "eth": 5,
}
# stats.macro_identity.asset_class — the family's asset-class group
# (parent of MACRO_TYPE_CODE: precious_metal covers gold+silver, energy
# covers nat_gas+crude_oil, crypto covers btc+eth)
MACRO_ASSET_CLASS_CODE: dict[str, int] = {
    "precious_metal": 0, "energy": 1, "crypto": 2,
}
# stats.macro_classification.macro_source — which stats table backs a
# classified macro series (0 = stats.macro_basic_stats / macro_identity,
# 1 = stats.us_index, 2 = stats.us_treasury, 3 = stats.us_short_rate;
# 4-8 = the PBoC policy tables behind the CN macro series of
# stats.v_cn_macro_series: debt_omo / debt_repo / debt_outright_repo /
# debt_mlf / debt_lpr; 9-13 = the PBoC monthly STATISTICS tables behind the
# same view: pboc_afre_flow / pboc_afre_stock / pboc_official_reserve /
# pboc_depository_corp_survey / pboc_overseas_rmb_assets)
MACRO_SOURCE_CODE: dict[str, int] = {
    "macro_daily": 0, "us_index": 1, "us_treasury": 2, "us_short_rate": 3,
    "debt_omo": 4, "debt_repo": 5, "debt_outright_repo": 6, "debt_mlf": 7,
    "debt_lpr": 8, "pboc_afre_flow": 9, "pboc_afre_stock": 10,
    "pboc_official_reserve": 11, "pboc_depository_corp_survey": 12,
    "pboc_overseas_rmb_assets": 13,
}
# stats.debt_credit_curve.credit_curve — WHICH ChinaBond credit-bond yield
# curve a row prices (converted at birth 2026-11-28). Code order is
# semantic: family order (中短期票据 → 城投债 → 二级资本债 → 同业存单),
# rating high → low inside a family. Three iconic grades per family — the
# ones daily credit-spread commentary quotes; the key IS the downloads'
# curve_key and the source file prefix (chinabond_bzqx_<key>_YYYY).
CREDIT_CURVE_CODE: dict[str, int] = {
    "mtn_aaa": 0,       # 中债中短期票据收益率曲线(AAA)
    "mtn_aa_plus": 1,   # 中债中短期票据收益率曲线(AA＋)
    "mtn_aa": 2,        # 中债中短期票据收益率曲线(AA)
    "lgbv_aaa": 3,      # 中债城投债收益率曲线(AAA)
    "lgbv_aa_plus": 4,  # 中债城投债收益率曲线(AA＋)
    "lgbv_aa_2": 5,     # 中债城投债收益率曲线(AA(2)) — the weaker half of the AA grade
    "t2_aaa_minus": 6,  # 中债商业银行二级资本债收益率曲线(AAA-)
    "t2_aa_plus": 7,    # 中债商业银行二级资本债收益率曲线(AA＋)
    "t2_aa": 8,         # 中债商业银行二级资本债收益率曲线(AA)
    "ncd_aaa": 9,       # 中债商业银行同业存单收益率曲线(AAA)
    "ncd_aa_plus": 10,  # 中债商业银行同业存单收益率曲线(AA＋)
    "ncd_aa": 11,       # 中债商业银行同业存单收益率曲线(AA)
}
# stats.debt_credit_curve.tenor (and analysis.debt_* tenor columns) —
# ChinaBond STANDARD-TENOR tokens (the source files' 标准期限说明 column,
# verbatim: Nd / Nm / Ny, codes 0..31 in ascending maturity so ORDER BY
# tenor IS the term structure), followed by the three composite MEAN
# tenors (codes 32..34, computed per curve per date in builds.bond):
#   32 'all'   — arithmetic mean across all published standard tenors (0..31)
#   33 'short' — arithmetic mean across short standard tenors (<= 1y, 0..17)
#   34 'long'  — arithmetic mean across long standard tenors (> 1y, 18..31;
#                absent for curves publishing no > 1y tenors, e.g. NCDs)
BOND_TENOR_CODE: dict[str, int] = {
    "0d": 0, "7d": 1, "14d": 2, "21d": 3,
    "1m": 4, "1.5m": 5, "2m": 6, "2.5m": 7, "3m": 8,
    "4m": 9, "5m": 10, "6m": 11, "7m": 12, "8m": 13,
    "9m": 14, "10m": 15, "11m": 16,
    "1y": 17, "2y": 18, "3y": 19, "4y": 20, "5y": 21, "6y": 22,
    "7y": 23, "8y": 24, "9y": 25, "10y": 26, "15y": 27,
    "20y": 28, "30y": 29, "40y": 30, "50y": 31,
    "all": 32, "short": 33, "long": 34,
}
# Standard-tenor code boundaries for the composite mean buckets:
#   short: code <= BOND_TENOR_SHORT_MAX_CODE (<= 1y, codes 0..17)
#   long:  BOND_TENOR_SHORT_MAX_CODE < code <= BOND_TENOR_STD_MAX_CODE (> 1y, 18..31)
#   all:   code <= BOND_TENOR_STD_MAX_CODE (all standard tenors, 0..31)
BOND_TENOR_SHORT_MAX_CODE: int = BOND_TENOR_CODE["1y"]
BOND_TENOR_STD_MAX_CODE: int = BOND_TENOR_CODE["50y"]
BOND_TENOR_MEAN_CODES: tuple[int, ...] = (
    BOND_TENOR_CODE["all"],
    BOND_TENOR_CODE["short"],
    BOND_TENOR_CODE["long"],
)
# static.debt_classification.credit_rating — the rating a ChinaBond CREDIT
# curve is graded at (the debt-type classification of the yield curves,
# 2026-11-29). Code order is the rating ladder high → low; AA(2) is
# ChinaBond's second layer inside the AA grade (its weaker half). The
# un-rated treasury curve ('cgb') carries no code (NULL).
CREDIT_RATING_CODE: dict[str, int] = {
    "aaa": 0, "aaa_minus": 1, "aa_plus": 2, "aa": 3, "aa_2": 4,
}
# stats.debt_cds.cds_index — WHICH ChinaMoney CDS index (CFETS-SHCH CDS指数,
# chinamoney.com.cn/chinese/cdsindx) a row quotes. Code order is the site's
# index tab order (the CDSIndexList record order): the flagship high-grade
# index first, then the private-enterprise index, then the three thematic
# CBR indexes. The key IS the downloads' index slug and source-file prefix
# (cds_his_<key>_YYYY).
CDS_INDEX_CODE: dict[str, int] = {
    "high_grade": 0,     # CFETS-SHCH-GTHT高等级CDS指数 (High Grade CDS Index)
    "private_ent": 1,    # CFETS-SHCH民企CDS指数 (Private Enterprise CDS Index)
    "yrd": 2,            # CFETS-SHCH-CBR长三角区域CDS指数 (Yangtze River Delta)
    "sci_tech": 3,       # CFETS-SHCH-CBR科创CDS指数 (Sci-Tech Innovation)
    "carbon_neutral": 4, # CFETS-SHCH-CBR碳中和CDS指数 (Carbon-Neutral)
}
# 3 = industry: composite industry entity (code = industry_id, e.g. BANKS)
# — the stats.industry_basic_stats pool-'all' slice as an analysis universe
# (mov_ave_spread + pe_and_dividends read it via stats.industry_identity)
# 4 = debt: the ChinaBond yield-curve domain (NOT a security class —
# static.debt_classification curve x bond_tenor series, code 'cgb_10y'
# shape) — the oracle tier's debt run scope (analysis.oracle_signals
# sec_type=4; no *_identity / *_basic_stats tables of its own)
# 5 = macro: the US + Global + CN macro series scope (NOT a security
# class — stats.macro_classification.code: 'ust', 'SPX', 'DXY', 'GC',
# 'Au99.99', 'omo_rate', 'lpr_1y' … backed by us_treasury / us_index /
# macro_basic_stats / us_short_rate and the PBoC tables through
# stats.v_cn_macro_series) — the analysis.mov_ave* family's macro run
# scope (sec_type=5)
SEC_TYPE_CODE: dict[str, int] = {
    "etf": 0, "index": 1, "stock": 2, "industry": 3, "debt": 4, "macro": 5,
    # 6 exchange (2026-12-09, user-directed "add in classification a new
    # scope exchange, that maps margins exchange") — the two venues'
    # official market-wide margin totals (analysis.exchange_margin_summary;
    # codes 'SS' / 'SZ'). A SCOPE, not a security class (like debt /
    # macro). The SIGNALS RISKS page's margin type rode it 2026-12-09,
    # narrowed away 2026-12-12 and — user-directed "for analysis signals
    # risk margin, only industry and exchange are included, remove other
    # scopes" — is back the same day as the margin type's second scope
    # (its rz_balance total as its EMA6; no contributing-membership).
    "exchange": 6,
}
# monitor.src_data_audit.src_type — WHICH source dataset a coverage-audit
# row covers (the Source Data Audit's type axis). Codes 0..2 repeat the
# sec_type numbers + labels ON PURPOSE: the audit's type column was
# sec_type until 2026-11-28 and the three security writers kept their
# values through the widening. 3 news / 4 ai_daily are the TEXT datasets
# (builds.text — the news pipeline sources + the AI daily stores): source
# datasets, not security classes — they never join the sec_type domain.
SRC_TYPE_CODE: dict[str, int] = {"etf": 0, "index": 1, "stock": 2,
                                 "news": 3, "ai_daily": 4}
ATTRIBUTION_TYPE_CODE: dict[str, int] = {"equal": 0, "trading_amt": 1}
TRADE_SIDE_CODE: dict[str, int] = {"BUY": 0, "SELL": 1}
# strategy.forecast_next_day.direction — the ±kσ next-day scenario's side
# of the move (the forecast register's own vocabulary, converted at birth)
FORECAST_DIRECTION_CODE: dict[str, int] = {"down": 0, "up": 1}
# strategy.forecast_next_day.kernel_state — the kernel blend's decision
# state at the forecast's synthetic bar (the _kernel.data_definitions
# STATE_* codes: no weighted gate signal / gate fires alone / amplified
# by an agreeing history / a disagreeing gate nullified)
KERNEL_STATE_CODE: dict[str, int] = {
    "inactive": 0, "gate": 1, "amplify": 2, "nullify": 3}
# strategy.portfolio_classification / portfolio_performance — which
# strategy surface's universe the portfolio rows mirror (1 pairs / 2 multi
# reserved for the future hedge-pair / multi-asset surfaces)
PORTFOLIO_MODE_CODE: dict[str, int] = {"singleton": 0, "pairs": 1, "multi": 2}
# strategy.portfolio_classification.category — the Portfolio tab's 4
# buckets: 0/1 the classification-driven debt split (ChinaBond curve sector
# RATES|CREDIT + bond-ETF industries), 2/3 the equity split by the
# defensive score rule (strategy/portfolio/config.py)
PORTFOLIO_CATEGORY_CODE: dict[str, int] = {
    "debt_treasury": 0, "debt_credit": 1,
    "equity_defensive": 2, "equity_high_vol": 3,
}
# strategy.training_trials.stage — WHICH stage of the kernel trainer's
# HIERARCHICAL search evaluated a trial (strategy/factors_and_algos/
# _kernel/train/search.py: Stage A gate → Stage B history → Stage C
# scaling — the amplification factor and the valuation / risk / position
# confidence scalers that read today only, set together by ONE exhaustive
# grid since 2026-12-14; codes 3 amplify / 4 today are the two stages it
# replaced on runs recorded 2026-12-12..14; the OOS ship gate stays the
# final arbiter). NULL row = a pre-staged flat-sweep trial.
TRAINING_STAGE_CODE: dict[str, int] = {
    "baseline": 0, "gate": 1, "history": 2, "amplify": 3, "today": 4,
    "scaling": 5,
}
# analysis.holiday_events.kind + analysis.holiday_days.to_kind / from_kind
# — the market-closure taxonomy of the holiday / weekend study
# (analysis.holiday_study): weekend = the plain Sat-Sun closure with no
# closed session; short_holiday = a public-holiday closure with 1..4
# closed sessions; long_holiday = a golden week (5+ closed sessions —
# 春节 / 国庆) OR two holiday closures bridged by fewer than 5 sessions
# (people take leave to join them into one long break — user-directed
# 2026-12-13)
HOLIDAY_KIND_CODE: dict[str, int] = {
    "weekend": 0, "short_holiday": 1, "long_holiday": 2,
}
# analysis.holiday_events.name / name_to + analysis.holiday_days.to_name /
# from_name — the festival a public-holiday closure belongs to, rule-named
# off its calendar span (the Oct-1 / Jan-1 / May-1 / Apr-4..6 anchors, the
# Jan-Feb golden week, a May-20..Jun closure = dragon_boat, a September
# one = mid_autumn). NULL = a weekend closure or a closure no rule names
HOLIDAY_NAME_CODE: dict[str, int] = {
    "new_year": 0, "spring_festival": 1, "qingming": 2, "labour_day": 3,
    "dragon_boat": 4, "mid_autumn": 5, "national_day": 6,
}
# analysis.holiday_study_days.scope — WHICH codes of the sec_type a study
# row's cross-section aggregates over: the run scope is a passed argument
# (_common.code_scope.CodeScope.kind) and the row records it
CODE_SCOPE_CODE: dict[str, int] = {
    "all": 0, "important": 1, "test": 2, "codes": 3,
}
# external request audit (monitor.external_resource_audit) — sub_type's
# domain is selected by resource_type (http -> ext_http_source,
# llm -> ext_llm_provider); 'other'=99 is the unrecognized fallback.
EXT_RESOURCE_CODE: dict[str, int] = {"http": 0, "llm": 1}
EXT_HTTP_SOURCE_CODE: dict[str, int] = {
    "sse": 0, "szse": 1, "bse": 2, "cffex": 3, "csindex": 4,
    "cnindex": 5, "chinabond": 6, "shibor": 7, "huatai": 8,
    "eastmoney": 9, "cninfo": 10, "gov": 11, "pboc": 12, "zhihu": 13,
    "sina": 14,
    # zhipu joins as an HTTP source for static.secret_config's
    # web_search rows (the BigModel web_search endpoint) — the audit
    # itself records zhipu traffic as ext_llm_provider.
    "zhipu": 15,
    # E Fund fund-site family (downloads.etf.efunds.*): efundcf.com.cn
    # detail pages and the www/api.efunds.com.cn fundlist/assetinfo backends.
    "efunds": 16,
    # SGE 上海黄金交易所 (downloads.macro.gold_silver): the sge.com.cn
    # daily spot bars backend.
    "sge": 17,
    # Binance public market-data mirror (downloads.macro.gold_silver):
    # data-api.binance.vision — the BTC/ETH daily klines backend.
    "binance": 18,
    # ChinaMoney 中国货币网 (downloads.bond.chinamoney): the CFETS money-market
    # portal — the FrrHis repo-fixing (回购定盘利率 FR/FDR) backend. The
    # shibor site is chinamoney-built but a separate host (its own suffix).
    "chinamoney": 19,
    "other": 99,
}
EXT_LLM_PROVIDER_CODE: dict[str, int] = {"zhipu": 0, "dummy": 1,
                                    "local": 2, "tencent": 3, "other": 99}
# static.secret_config.secret_type — the credential family a secret row
# serves; the row's provider domain is selected by it (llm / jev /
# tokenization -> ext_llm_provider, web_search -> ext_http_source — the
# audit's selected-domain pattern). jev = the local-model host's Jev /
# System One decision model (onejev-1.6-4b, /v1/systemone);
# tokenization = its StructBERT word segmenter (word-segmenter-zh,
# /v1/tokenization/segment) — both retyped out of llm 2026-11-11 (the
# deep agent's chat config reads ONLY llm rows); ocr = its PaddleOCR-VL
# image transcriber (paddleocr-vl-1.6, /v1/ocr); pdf_parse = its
# PDF-Extract-Kit parsing model (pdf-extract-kit-1.0,
# /v1/pdf/parse — the PDF→Markdown lane's layout + table engine).
SECRET_TYPE_CODE: dict[str, int] = {"llm": 0, "web_search": 1,
                                    "jev": 2, "tokenization": 3,
                                    "ocr": 4, "pdf_parse": 5}
# static.secret_config.sub_type — the credential SERVICE TIER, one
# shared domain across both secret_types (general = the standard tier
# — glm flash chat models, the offline dummy, generic content search;
# pro = the paid-pro tier — the zhipu search_pro web-search engine).
SECRET_SUB_TYPE_CODE: dict[str, int] = {"general": 0, "pro": 1}
# static.secret_config.input_modality / output_modality — the MODALITY
# PROFILE a credential's model accepts / produces, ONE shared domain
# across both columns (text = plain text in/out; text+vision = it also
# accepts images — the VLM case, glm-5.3-flash; text+image-gen = it
# also GENERATES images; audio = audio in/out; image = IMAGES ONLY in,
# no text part — the OCR lane; other = 99). DEFAULT 0 —
# an unspecified modality is plain text.
LLM_MODALITY_CODE: dict[str, int] = {"text": 0, "text+vision": 1,
                                     "text+image-gen": 2, "audio": 3,
                                     "image": 4, "other": 99}
# DB health sampler (monitor.db_health) — replication_state is the WAL
# shipping state as seen from the SAMPLED instance (primary: the standby's
# pg_stat_replication.state; replica: pg_stat_wal_receiver.status);
# 'none'=99 = no standby attached / receiver absent.
DB_INSTANCE_CODE: dict[str, int] = {"primary": 0, "replica": 1}
DB_REPLICATION_STATE_CODE: dict[str, int] = {
    "streaming": 0, "catchup": 1, "startup": 2, "backup": 3,
    "stopping": 4, "connecting": 5, "stopped": 6, "none": 99,
}
# Per-table workload audit (monitor.db_table_audit.write_flag /
# monitor.db_table_alert.severity) — the write-heavy verdict of
# database/db_table_audit.py: (ins+upd+del rows)/s over the sample window
# vs the fixed amber/red thresholds. Code order is semantic: best -> worst.
DB_WRITE_FLAG_CODE: dict[str, int] = {"ok": 0, "amber": 1, "red": 2}
# SQL statement audit (monitor.sql_audit.stmt_kind) — the statement's
# write-vs-read kind, classified by database/sql_audit.py at write time
# from the normalized text's leading keyword (SELECT/TABLE/VALUES/SHOW/
# EXPLAIN read; INSERT/UPDATE/DELETE/MERGE/COPY/DDL + the maintenance
# verbs write; utility statements SET/BEGIN/COMMIT/... other). 99 =
# other is the fallback sentinel — only utility / unrecognized
# statements land there.
DB_STMT_KIND_CODE: dict[str, int] = {"read": 0, "write": 1, "other": 99}
# Maintainer backup audit (maintenance.src_data_backup) — the robocopy
# batch's scope and outcome; status derives from robocopy's exit code
# bits (0-3 ok, 4-7 mismatches present, 8+ copy failures / fatal).
BACKUP_MODE_CODE: dict[str, int] = {"full": 0, "incremental": 1}
BACKUP_STATUS_CODE: dict[str, int] = {"ok": 0, "partial": 1, "failed": 2}
# Non-daily task completeness verdict (monitor.non_daily_task_state.state)
# — the identity-grounded check result of one non-daily orchestration
# task (monthly/quarterly/semiannual tiers) evaluated by the monitor
# area's NonDailyOps; the maintainer's Saturday backfill re-runs 'missing'
# rows weekly until they pass. Code order is semantic: unknown ->
# complete -> missing -> the check itself failed.
NON_DAILY_STATE_CODE: dict[str, int] = {
    "unknown": 0, "complete": 1, "missing": 2, "check_failed": 3,
}
# The chunked-run header of ONE non-daily task
# (monitor.non_daily_task_state.run_state), written by the shared
# chunk-progress engine (_common/non_daily_progress.py) at
# begin/chunk boundaries/finish and reaped by NonDailyOps to
# 'interrupted' when the run's heartbeat dies — a resumed run finds the
# ledger kept and skips its done chunks. Code order is semantic: idle
# -> running -> interrupted -> done / failed.
NON_DAILY_RUN_STATE_CODE: dict[str, int] = {
    "idle": 0, "running": 1, "interrupted": 2, "done": 3, "failed": 4,
}
# The per-work-item ledger of the same chunked runs
# (monitor.non_daily_progress.state): the engine skips 'done' rows on
# resume, retries 'failed' rows (error carries why), and re-opens
# 'running' rows whose run was reaped. Code order is semantic: pending
# -> running -> done -> failed.
NON_DAILY_CHUNK_STATE_CODE: dict[str, int] = {
    "pending": 0, "running": 1, "done": 2, "failed": 3,
}
# Orchestration arrangement verdict (monitor.orchestration_task_state.state)
# — the run / don't-run decision of ONE orchestration-tier service,
# computed by the monitor area's OrchestrationArranger from the
# service_config freq window vs the last successful exit (the same rule
# as the UI run guard's freq auto-skip), or — for a service with a
# declared data pre-check — from what that pre-check found: 'due' = run
# it in the arranged pass; 'not_due' = the freq window holds (or once +
# a success ever) or the pre-check found no work — the nightly chain
# skips the step instead of spawning a no-op. Code order is semantic:
# unknown -> due -> not_due.
ORCHESTRATION_PLAN_STATE_CODE: dict[str, int] = {
    "unknown": 0, "due": 1, "not_due": 2,
}
# The EVIDENCE behind the arrangement verdict
# (monitor.orchestration_task_state.basis): 'calendar' = the service
# declares no data pre-check, so the freq-calendar rule decided; the
# rest are the nightly chain's data pre-check over the latest closed
# sessions — 'data_present' (every expected session is in the
# service's data table), 'db_missing' (a session is absent
# and no source-csv stage applies — the service runs to produce it),
# 'csv_present' (absent from the table but its source csv is
# downloaded — a download skips, its build loads), 'csv_missing'
# (absent and not downloaded either — a download runs, a build waits),
# 'check_failed' (the pre-check errored — the service runs fail-open).
ORCHESTRATION_PLAN_BASIS_CODE: dict[str, int] = {
    "calendar": 0, "data_present": 1, "db_missing": 2,
    "csv_present": 3, "csv_missing": 4, "check_failed": 5,
}
# Cross-service caution trail (monitor.caution_log — source /
# severity_level). Source: a running service hitting an error, an AI run
# flagging something suspicious, a pending bug noted by hand
# (python -m _common.caution_log). Severity code order is semantic,
# best -> worst (service errors default to 'error', AI suspicions to
# 'warning', AI [CRITICAL] findings are 'critical').
CAUTION_SOURCE_CODE: dict[str, int] = {"service": 0, "ai": 1, "manual": 2}
CAUTION_SEVERITY_CODE: dict[str, int] = {
    "info": 0, "warning": 1, "error": 2, "critical": 3,
}
# The downward command mailbox (monitor.service_command.command — Phase
# 4 of the 2026-11-21 control unification plan): the cooperative
# commands a running child claims+consumes from its heartbeat thread;
# SIGTERM stays the backstop.
SERVICE_COMMAND_CODE: dict[str, int] = {
    "flush_now": 0, "pause": 1, "resume": 2,
}
# The child-REPORTED progress (monitor.service_heartbeat.progress_phase
# / progress_state): the three-phase machine per run and the run state
# at its safe checkpoints; a FRESH beat with 'paused' is a DELIBERATE
# pause, not a wedged runtime. NULL columns = never reported.
PROGRESS_PHASE_CODE: dict[str, int] = {
    "downloading": 0, "reading": 1, "writing": 2,
}
PROGRESS_STATE_CODE: dict[str, int] = {
    "running": 0, "pausing": 1, "paused": 2, "done": 3,
}
# The root cache-watermark watchdog (monitor.host_health.watchdog_state
# — the 75%/65% page-cache drop loop scripts/wsl_cache_watchdog.sh runs
# as root from the WSL boot hook): the loop's health order, best ->
# worst. NULL column = the watchdog never wrote a status.
CACHE_WATCHDOG_STATE_CODE: dict[str, int] = {
    "ok": 0, "reclaiming": 1, "degraded": 2, "stale": 3,
}
# The host_health sample mode (monitor.host_health.mode — the Computer
# tab's feed): 0 intraday = the resident's per-pass sample (the live
# feed); 1 archive = the maintainer's computed daily aggregate
# (database/host_health_archive.py — the intraday rows are the source
# of truth). is_archive is the row's filter twin of mode = 1.
HOST_HEALTH_MODE_CODE: dict[str, int] = {
    "intraday": 0, "archive": 1,
}
# the generic analysis intermediate-result cache
# (analysis_signals.analysis_cache.kind) — which analysis owns the row's
# cache jsonb
ANALYSIS_CACHE_KIND_CODE: dict[str, int] = {"boost_derivation": 0}
# the kind of PORTFOLIO an analysis_signals.portfolio_signal_rules row
# groups (the portfolio tier's OWN vocabulary — what the code IS as a
# portfolio, not the signal family that measured it): the two-leg
# long–long negatively-correlated hedge pair ('A~B' composite code —
# the hedge_pairs family's universe)
PORTFOLIO_TYPE_CODE: dict[str, int] = {"neg_corr_hedge_pair": 0}
# WHICH PORTFOLIO RULE a portfolio_signal_rules row is within its
# portfolio_type (2026-10-25 split: one row per code x type x sub —
# the merged row per pair carried both rules' subs under one
# rule_params.subs before). Selected by the row's own orchestrating
# signal_sub_type (hedge_pairs: hp_entry_trio -> trio_wash;
# hp_entry_spread / hp_exit_spread -> spread). The registered mov_rsi
# cells (the is_in_portfolio TRUE tier) map INTO these rows through
# signal_rule_ids only — never portfolio rows themselves. 2 debt_wash =
# hp_debt_wash (2026-11-29, the DEBT mode — the pair's TWO legs since the
# same-day two-leg refactor: a broad-market index in its own RSI
# capitulation tail while the ChinaBond yield leg — the treasury curve at
# 1Y/5Y/10Y/30Y or a credit curve at its tenor — rallies, its yield at or
# below kσ under its trailing 20-row mean; pair code
# '<index>~<curve>_<tenor>'). 3 debt_blowoff = hp_debt_blowoff (2026-12-02,
# the both-directions rule — the wash's MIRROR on its OWN portfolio row:
# SELL the index at its blow-off top tail under the yield-SPIKE anchor,
# BUY the bond).
PORTFOLIO_SUB_TYPE_CODE: dict[str, int] = {
    "trio_wash": 0, "spread": 1, "debt_wash": 2, "debt_blowoff": 3}
# quantitative roof/floor (resistance/support) level estimate methods
# (analysis.mov_ave_spreads_roof_floor_estimates.method) — registry order =
# the roof_floor_estimate/methods registry; 'median' is the cross-method
# consensus row (NaN-skipping median of the five methods above it)
ROOF_FLOOR_METHOD_CODE: dict[str, int] = {
    "trendline": 0, "donchian": 1, "quantile": 2,
    "channel": 3, "boll": 4, "median": 5,
}
# the rise/fall leg state off a whole-window extreme
# (analysis.mov_ave_spreads_roof_and_floor_lines.rise_over_period /
# fall_over_period) — rise anchors on the period window's lowest valid
# close, fall on the highest; one domain serves both columns and the
# column picks the reading (rise 1 = rising off the trough, fall 1 =
# falling off the peak); 0 at_extreme = the close sits exactly on the
# extreme (today is the trough/peak, or price returned to it)
EXTREME_LEG_CODE: dict[str, int] = {"at_extreme": 0, "extending": 1}
# rebound-audit outcome of a recorded extreme
# (analysis.mov_ave_spreads_roof_floor_rebounds.outcome) — the audit's
# funnel order: no rebound -> never retested -> held / broken / unresolved
RF_REBOUND_OUTCOME_CODE: dict[str, int] = {
    "no_rebound": 0, "never_retested": 1, "held": 2,
    "broken": 3, "unresolved": 4,
}
# the Rise/Fall Asymmetry composite (analysis_composites.rise_fall_legs /
# rise_fall_reliefs .side) — the zigzag leg direction (2026-12-18): a leg
# is a confirmed >=REVERSAL_PCT close swing between alternating pivots
RF_LEG_SIDE_CODE: dict[str, int] = {"rise": 0, "fall": 1}
# analysis_composites.rise_fall_daily.speed_state — the write-time
# classification of the window's speed_ratio (median rise-leg speed /
# median |fall-leg speed|): fall_fast = falls run sharper than rises,
# rise_fast = the A-share "elevator up, stairs down" shape
RF_SPEED_STATE_CODE: dict[str, int] = {
    "fall_fast": 0, "balanced": 1, "rise_fast": 2,
}
# analysis_composites.rise_fall_daily.relief_state — the write-time
# classification of the window's retracement_frac (relief moves /
# |fall move|): one_way = capitulation-style one-way declines, choppy =
# heavy relief rallies sold into (supply-overhang grind)
RF_RELIEF_STATE_CODE: dict[str, int] = {
    "one_way": 0, "mild_relief": 1, "choppy": 2,
}
# the dominant investing logic of a llm.llm_qa_by_research row's
# underlying industry/security (logic_label) — 99 other = the fallback
# (the logic did not fit / the model could not classify); first text.*
# LLM-layer enum converted to the label-code contract (2026-10-27)
RESEARCH_LOGIC_CODE: dict[str, int] = {
    "growth": 0, "value": 1, "dividend": 2, "commodity": 3,
    "cyclical": 4, "defensive": 5, "quality": 6, "theme": 7,
    "other": 99,
}
# llm.ai_prompts.prompt_type — the prompt row's role in a deep-agent
# run: 0 system = the run's standing prompt, 1 skills = an approach
# instruction (the UI Skills picker's rows), 2 plan = a generation-plan
# prompt, 3 internal = the agent's own machinery prompt (planner system,
# step addendum, spawn addenda — seeded from the Python constants, hidden
# from the Skills picker), 4 tool = a tool description (one row per
# model-callable tool — seeded from the deep-agent tool classes'
# DEFAULT_DESCRIPTION constants by static/ai_prompts/10_tool_prompts.sql,
# overriding the built-in schema text fail-soft at run start; hidden from
# the Skills picker). Second llm.* LLM-layer enum converted
# (2026-10-29), internal added 2026-11-01, tool added 2026-11-02
PROMPT_TYPE_CODE: dict[str, int] = {"system": 0, "skills": 1, "plan": 2,
                                    "internal": 3, "tool": 4}
# llm.deep_agent_contexts.kind — which payload a context row carries.
# Code order = the run's data flow: the plan node's plan JSON, each
# step's input notes and tick result note, a spawned subagent's final
# answer, the runner's HARDCODED result node's fixed output (the
# run's final answer document — the UI Result view's display source),
# the supervisor node's main-path review (2026-11-02), and a MIDDLE
# graph's final output node payload (the CUSTOM graph's synthesis —
# what the next graph in the three-graph chain reads as its input,
# 2026-11-06). Third llm.* LLM-layer enum converted (2026-10-31)
AGENT_CONTEXT_KIND_CODE: dict[str, int] = {
    "plan": 0, "step-input": 1, "step-result": 2,
    "subagent-result": 3, "final-result": 4, "supervisor-review": 5,
    "graph-output": 6,
}
# llm.deep_agent_langgraph_templates.type — which of a run's three
# chained LangGraphs a template drives (the three-graph refactor,
# 2026-11-06): 0 plan = a saved plan template (reuse skips the
# planning session), 1 custom = a saved custom-graph step set
# (reserved — the on-demand graph the planner builds is type custom
# at runtime), 2 result = the result graph's fixed four-review-wave
# definition (the seeded default-result-wave row). Fifth llm.*
# vocabulary converted (2026-11-06)
LANGGRAPH_TYPE_CODE: dict[str, int] = {
    "plan": 0, "custom": 1, "result": 2,
}
# The Thread Graph's "agent steps" list (sql_views .../ai-thread/
# state_agent_steps.sql) — which kind of step a row is (2026-11-12):
# 0 inference = one LLM request (a chat completion through the
# provider), 1 spawn = one spawned sub node collapsed — input is the
# fresh prompt the spawn was given, output is the sub node's FINAL
# output (its answer or error); the sub node's own intermediates stay
# at the child node. 2 decision = one System One (jev) decision read,
# 3 tokenization = one StructBERT segmentation op — both recorded in
# llm.deep_agent_aux_steps and NEVER loaded into an LLM context
# (UI-display only). Sixth llm.* vocabulary
AGENT_STEP_TYPE_CODE: dict[str, int] = {
    "inference": 0, "spawn": 1, "decision": 2, "tokenization": 3,
    # 4 fork (2026-11-13) = one inherit-context sub node collapsed — the
    # child CONTINUED a deep copy of its parent's transcript
    # (deep_agent_states.child_kind 1) instead of starting fresh.
    "fork": 4,
}
# llm.deep_agent_states.child_kind — how a child state row
# (parent_state_id set) was raised (2026-11-13): 0 spawn = a
# FRESH-context sub node (spawn_subagent — goal + business context
# only, never the parent transcript), 1 fork = an INHERIT-context sub
# node (fork_subagent — continues a deep copy of the parent's
# transcript plus a fork directive, foreground — the parent awaits).
# NULL = a top-level row (not a child); child rows predating the
# column read as spawn. 2 abandoned (2026-11-13) = the drift fork's
# ABANDONED pre-fork tail stub — the drifted segment after the fork
# point, settled skipped with the drift note; the canvas demotes it to
# the right-side edge path beside the forked continuation. Seventh
# llm.* vocabulary
AGENT_CHILD_KIND_CODE: dict[str, int] = {
    "spawn": 0, "fork": 1, "abandoned": 2, "resume": 3,
}
# text.search_lexicon_df.search_table — which searchable table a high-DF
# lexeme row's document frequency counts. Code order = TSV_SPECS order
# (_common/tokenization/search_indexing.py): the news corpus first, then
# the Q&A tables; fourth text.* vocabulary (2026-11-01)
SEARCH_TABLE_CODE: dict[str, int] = {
    "news": 0, "news_comments": 1, "news_digestions": 2,
    "llm_qa": 3, "llm_qa_by_ask": 4, "llm_qa_by_research": 5,
}
# text.news_digestions.category — the discourse category of a digested
# article (the fake-news detector's first lane, 2026-11-17): what KIND of
# text the item is decides what "fake" can even mean. 0 discussion = asks
# / invites discussion (most zhihu items — 明天怎么走？), 1 analysis =
# evidence-based market analysis, 2 opinion = a personal stance without a
# definite call, 3 statement = an EXPLICIT directional call (明天涨) — the
# only category the disingenuous-question fake verdict builds on;
# 99 other = read not confident (and the legacy-row default). Eighth
# text/llm vocabulary (2026-11-17)
NEWS_CATEGORY_CODE: dict[str, int] = {
    "discussion": 0, "analysis": 1, "opinion": 2,
    "statement": 3, "other": 99,
}
# text.news_providers.news_type — the origin's MEDIA type (2026-11-21):
# what kind of outlet the origin is, read against the audit metrics (a
# fake share concentrated in social_media origins is the expected shape;
# the same share in financial_report is the alarm). Derived from
# text.news.source by the registry sync's classify
# (text/news_classify — curated platform list + official-media/social
# substring guards; everything unmapped defaults to news_article, the
# scraped-portal norm). Ninth text.* vocabulary
NEWS_TYPE_CODE: dict[str, int] = {
    "news_article": 0,      # news portals + official news (gov, ndrc, web)
    "financial_report": 1,  # pboc_lpr / pboc_omo / pboc_oma releases
    "social_media": 2,      # zhihu / xueqiu / weibo / guba / communities
    "ai_digest": 3,         # ai_daily — the repo's own AI digest
    "other": 99,
}
# text.news_providers.provider_type — the origin's PROVIDER family
# (2026-11-27): WHO runs the outlet, the coarse bucket the News page's
# provider menu groups by (three-level: provider_type → provider →
# author). Derived from text.news.source by the registry sync's classify
# (text/news_classify — pipeline exact map + the official-media/social
# substring guards; everything unmapped is a scraped web source). Tenth
# text.* vocabulary
PROVIDER_TYPE_CODE: dict[str, int] = {
    "prc_gov": 0,      # official gov-family pipelines (gov*, ndrc, pboc_*)
    "social_media": 1, # UGC platforms
    "ai_digest": 2,    # ai_daily — the repo's own AI digest
    "web": 3,          # scraped web portals (the long tail — the default)
    "other": 99,
}
# static.fin_sentiment_dict.polarity — the CFSD 中文金融情感词典
# (姜富伟/孟令超/唐国豪) word's polarity (2026-11-21): 8,793 words built by
# translating the Loughran-McDonald dictionary into Chinese and expanding
# with word2vec over Chinese financial corpora; A-share validated
# (媒体文本情绪与股票回报预测, 经济学(季刊) 2021(4)). 2 both = the 21 words
# the source lists in BOTH sheets (context-dependent sign — 冷静/大胆/揭示);
# the PK(word) table stores one row per word, so they carry their own code.
# Source of record: database/sql/static/fin_sentiment_dict/ (01..03 seeds).
# Tenth text/llm vocabulary
FIN_DICT_POLARITY_CODE: dict[str, int] = {
    "negative": 0, "positive": 1, "both": 2,
}
# text.news_text_daily.scope_kind — which scope a daily news-text row
# speaks for (2026-11-22; reshaped 2026-12-12): 0 market_all = THE
# market scope, the only produced one (the digested articles about the
# market, read vs the SSE Composite, split per news_source_class);
# 1 market_recap (the BROAD_SSE-tagged recap subset), 2 industry and
# 3 sector (the 2026-11 event-day rows) are LEGACY rows — no longer
# produced, the codes stay so the stored rows keep decoding.
# Eleventh text/llm vocabulary
NEWS_SCOPE_KIND_CODE: dict[str, int] = {
    "market_all": 0, "market_recap": 1, "industry": 2, "sector": 3,
}
# text.news_text_daily.source_class — WHICH kind of source the day's
# mood is read from (2026-12-12). The market link differs by class
# (2023+ same-day r with the index return: social 0.66 / web 0.14 /
# official 0.02), so each class carries its own row and is never
# blended: 0 all = every class together, 1 social = provider_type
# social_media, 2 official = provider_type prc_gov, 3 web =
# provider_type web / ai_digest / other
NEWS_SOURCE_CLASS_CODE: dict[str, int] = {
    "all": 0, "social": 1, "official": 2, "web": 3,
}
# text.news_digestions.importance_rank — the article's policy-importance
# rank (2026-12-07), the threshold-mapped jev score read over the 3-level
# policy-importance criteria (llm_agents.news_digestions.jev_digest,
# behind the official keyword gate). Code order = ascending importance:
# 0 general = ordinary market information, 1 ministry = concrete policy
# moves by the economic ministries (央行 / 发改委 / 财政部 / 证监会 …),
# 2 central = the top-tier official meetings and top-leadership economic
# statements (中央经济工作会议, 政治局会议, 中央财经委员会, 国务院常务
# 会议 on the economy, 重大刺激政策). NULL on a row = the read has not
# run (below the gate or not yet read) — NULL is "not ranked", never
# "unimportant". Twelfth text/llm vocabulary
NEWS_IMPORTANCE_CODE: dict[str, int] = {
    "general": 0, "ministry": 1, "central": 2,
}

# text.news_topic_presence (+ text.news_topic_keywords) — the keyword-
# presence panel per news TOPIC (2026-12-13). A topic is one category of
# the seeded keyword vocabulary (static.keyword_maps): industry rows
# carry their industry_id TEXT, the other two kinds their code in
# category_code (kw_market / kw_theme).
NEWS_TOPIC_KIND_CODE: dict[str, int] = {
    "industry": 0, "market_state": 1, "theme": 2,
}

# text.news_topic_presence.trend_level — how far the topic's presence
# rose above its own trailing baseline that day (article floors ride the
# z cuts: 2 / 3 / 5 articles for elevated / burst / strong).
NEWS_TREND_LEVEL_CODE: dict[str, int] = {
    "none": 0, "elevated": 1, "burst": 2, "strong": 3,
}

# text.news_images.is_ocr_done — the news image stage's settled outcome
# per DISTINCT image (sha256 of the bytes), in the stage's reading order:
# the gate verdict first, then the two successful second-stage reads,
# then the unusable transcription (builds.text.image_text.NewsImageStore,
# 2026-12-14). Rows exist only in these settled states — a failed read
# writes nothing, so the next run retries the image.
NEWS_IMAGE_STATE_CODE: dict[str, int] = {
    "gate_other": 0, "text_ocr_done": 1, "chart_done": 2, "ocr_unusable": 3,
}

# static.keyword_maps (database/sql/static/keyword_maps/) — the seeded
# keyword → category map for news-text auditing (2026-11-01). Industry rows
# carry industry_id TEXT (the standing exception); the other two columns
# below decode its categorical columns.
# kw_category_type — keyword_maps.category_type: which family the row's
# category belongs to. Market / broadmarket keywords are extracted as
# keywords but never set text.news.industry_id. Skip rows are the
# low-semantic function-word vocabulary (其实/也/就是说; the/a/of — en rows
# carry language=1, seeded in 05_seed_skip.sql) the search-index
# tokenization post-process drops from every token stream — never
# extracted as keywords, both target columns NULL. The component families
# 4..7 (adj / adv / adv_noun / adv_verb — 大幅/强势/高位/持续, seeded in
# 06_seed_components.sql) are the grammatical modifier layer that composes
# with the market direction verbs in the keyword n-gram matcher — kept in
# the token streams (unlike skip), never extracted (like skip), both
# target columns NULL (2026-11-01). 8 funding / 9 official (2026-12-07)
# are the jev-verdict KEYWORD GATES: a title/content match against the
# family's rows admits the article to the funding-inflow /
# policy-importance jev read (llm_agents.news_digestions.jev_digest) —
# never extracted, both target columns NULL.
KW_CATEGORY_TYPE_CODE: dict[str, int] = {
    "industry": 0, "market": 1, "broadmarket": 2, "skip": 3,
    "adj": 4, "adv": 5, "adv_noun": 6, "adv_verb": 7,
    "funding": 8, "official": 9,
}
# kw_market — keyword_maps.category_code when category_type=market: the
# market-state description the keyword evidences (下跌 → px_dn, 放量 →
# vol_up, …). Family-grouped code order: price direction, extremes, gaps,
# limits, recovery/retracement, participation, divergence, sentiment,
# crowd mood + positioning, technical level breaks (up/dn pairs).
KW_MARKET_CODE: dict[str, int] = {
    "px_up": 0, "px_dn": 1, "sharp_up": 2, "sharp_dn": 3,
    "gap_up": 4, "gap_dn": 5, "limit_up": 6, "limit_dn": 7,
    "rebound": 8, "pullback": 9, "vol_up": 10, "vol_dn": 11,
    "divergence": 12, "bullish": 13, "bearish": 14, "volatile": 15,
    "mood": 16, "position": 17, "break_up": 18, "break_dn": 19,
}
# kw_pos — keyword_maps.parts_of_speech: the keyword's dominant lexical
# class. verb = predicates (verbs AND adjectives — both negate the same
# way: 并不强势); noun_verb = dual-class words used as both (回调 as "a
# pullback" / "to pull back"); noun = things (银行, 涨幅, 情绪); function =
# 虚词 (adverbs / conjunctions / particles / discourse markers — the skip
# rows' class, no lexical content). Industry keywords are topic nouns; the
# audit's negation handling keys on keyword_maps.is_negation (curated,
# seeded true for verb/noun_verb + the evaluative nouns
# 利好/利空/牛市/熊市/恐慌/通胀/通缩).
KW_POS_CODE: dict[str, int] = {
    "noun": 0, "verb": 1, "noun_verb": 2, "function": 3,
}
# kw_language — keyword_maps.language: the keyword's language. The seed
# files default to zh (0); the English rows in statics/08_seed_english.sql
# carry en (1) explicitly.
KW_LANGUAGE_CODE: dict[str, int] = {
    "zh": 0, "en": 1,
}
# kw_theme — keyword_maps.category_code when category_type=broadmarket:
# the macro-policy theme (no catalog industry). Order = the former
# downloads/macro/gov/keywords.json broadmarket key order.
KW_THEME_CODE: dict[str, int] = {
    "economy": 0, "monetary": 1, "fiscal": 2, "trade": 3, "reform": 4,
    "employment": 5, "environment": 6, "demographic": 7, "investment": 8,
    "consumption_macro": 9, "prices": 10, "industrial_policy": 11,
    "financial_stability": 12,
}

LABEL_MAPS: dict[str, dict[str, int]] = {
    "regime": REGIME_CODE,
    "side": SIDE_CODE,
    "action": ACTION_CODE,
    "oracle_action": ORACLE_ACTION_CODE,
    "no_action_reason": NO_ACTION_REASON_CODE,
    "trend": TREND_CODE,
    "signal_type": SIGNAL_TYPE_CODE,
    "signal_sub_type": SIGNAL_SUB_TYPE_CODE,
    "weighting": WEIGHTING_CODE,
    "rank_side": RANK_SIDE_CODE,
    "pool_size": POOL_SIZE_CODE,
    "aggregation_src": AGGREGATION_SRC_CODE,
    "pair_grain": PAIR_GRAIN_CODE,
    "stock_change_bucket": STOCK_CHANGE_BUCKET_CODE,
    "px_speed": PX_SPEED_CODE,
    "vol_state": VOL_STATE_CODE,
    "spread_verdict": SPREAD_VERDICT_CODE,
    "ma_alignment": MA_ALIGNMENT_CODE,
    "ohlcv_input": OHLCV_INPUT_CODE,
    "board": BOARD_CODE,
    "sec_owner_type": SEC_OWNER_TYPE_CODE,
    "sec_owner_sub_type": SEC_OWNER_SUB_TYPE_CODE,
    "holder_list_type": HOLDER_LIST_TYPE_CODE,
    "stock_report_dividend_kind": STOCK_REPORT_DIVIDEND_KIND_CODE,
    "option_type": OPTION_TYPE_CODE,
    "skew_type": SKEW_TYPE_CODE,
    "contract_type": CONTRACT_TYPE_CODE,
    "macro_type": MACRO_TYPE_CODE,
    "asset_class": MACRO_ASSET_CLASS_CODE,
    "macro_source": MACRO_SOURCE_CODE,
    "credit_curve": CREDIT_CURVE_CODE,
    "bond_tenor": BOND_TENOR_CODE,
    "credit_rating": CREDIT_RATING_CODE,
    "cds_index": CDS_INDEX_CODE,
    "sec_type": SEC_TYPE_CODE,
    "src_type": SRC_TYPE_CODE,
    "attribution_type": ATTRIBUTION_TYPE_CODE,
    "trade_side": TRADE_SIDE_CODE,
    "forecast_direction": FORECAST_DIRECTION_CODE,
    "kernel_state": KERNEL_STATE_CODE,
    "portfolio_mode": PORTFOLIO_MODE_CODE,
    "portfolio_category": PORTFOLIO_CATEGORY_CODE,
    "training_stage": TRAINING_STAGE_CODE,
    "holiday_kind": HOLIDAY_KIND_CODE,
    "holiday_name": HOLIDAY_NAME_CODE,
    "code_scope": CODE_SCOPE_CODE,
    "ext_resource": EXT_RESOURCE_CODE,
    "ext_http_source": EXT_HTTP_SOURCE_CODE,
    "ext_llm_provider": EXT_LLM_PROVIDER_CODE,
    "secret_type": SECRET_TYPE_CODE,
    "secret_sub_type": SECRET_SUB_TYPE_CODE,
    "llm_modality": LLM_MODALITY_CODE,
    "db_instance": DB_INSTANCE_CODE,
    "db_replication_state": DB_REPLICATION_STATE_CODE,
    "db_write_flag": DB_WRITE_FLAG_CODE,
    "db_stmt_kind": DB_STMT_KIND_CODE,
    "backup_mode": BACKUP_MODE_CODE,
    "backup_status": BACKUP_STATUS_CODE,
    "non_daily_state": NON_DAILY_STATE_CODE,
    "non_daily_run_state": NON_DAILY_RUN_STATE_CODE,
    "non_daily_chunk_state": NON_DAILY_CHUNK_STATE_CODE,
    "orchestration_plan_state": ORCHESTRATION_PLAN_STATE_CODE,
    "orchestration_plan_basis": ORCHESTRATION_PLAN_BASIS_CODE,
    "caution_source": CAUTION_SOURCE_CODE,
    "caution_severity": CAUTION_SEVERITY_CODE,
    "service_command": SERVICE_COMMAND_CODE,
    "progress_phase": PROGRESS_PHASE_CODE,
    "progress_state": PROGRESS_STATE_CODE,
    "cache_watchdog_state": CACHE_WATCHDOG_STATE_CODE,
    "host_health_mode": HOST_HEALTH_MODE_CODE,
    "analysis_cache_kind": ANALYSIS_CACHE_KIND_CODE,
    "portfolio_type": PORTFOLIO_TYPE_CODE,
    "portfolio_sub_type": PORTFOLIO_SUB_TYPE_CODE,
    "roof_floor_method": ROOF_FLOOR_METHOD_CODE,
    "extreme_leg": EXTREME_LEG_CODE,
    "rf_rebound_outcome": RF_REBOUND_OUTCOME_CODE,
    "rf_leg_side": RF_LEG_SIDE_CODE,
    "rf_speed_state": RF_SPEED_STATE_CODE,
    "rf_relief_state": RF_RELIEF_STATE_CODE,
    "valuation_type": VALUATION_TYPE_CODE,
    "valuation_sub_type": VALUATION_SUB_TYPE_CODE,
    "valuation_horizon": VALUATION_HORIZON_CODE,
    "valuation_side": VALUATION_SIDE_CODE,
    "valuation_target": VALUATION_TARGET_CODE,
    "risk_type": RISK_TYPE_CODE,
    "risk_sub_type": RISK_SUB_TYPE_CODE,
    "risk_horizon": RISK_HORIZON_CODE,
    "risk_side": RISK_SIDE_CODE,
    "risk_target": RISK_TARGET_CODE,
    "trend_regime_type": TREND_REGIME_TYPE_CODE,
    "trend_regime_sub_type": TREND_REGIME_SUB_TYPE_CODE,
    "research_logic": RESEARCH_LOGIC_CODE,
    "prompt_type": PROMPT_TYPE_CODE,
    "agent_context_kind": AGENT_CONTEXT_KIND_CODE,
    "langgraph_type": LANGGRAPH_TYPE_CODE,
    "agent_step_type": AGENT_STEP_TYPE_CODE,
    "agent_child_kind": AGENT_CHILD_KIND_CODE,
    "search_table": SEARCH_TABLE_CODE,
    "news_category": NEWS_CATEGORY_CODE,
    "news_type": NEWS_TYPE_CODE,
    "provider_type": PROVIDER_TYPE_CODE,
    "fin_dict_polarity": FIN_DICT_POLARITY_CODE,
    "news_scope_kind": NEWS_SCOPE_KIND_CODE,
    "news_source_class": NEWS_SOURCE_CLASS_CODE,
    "news_importance": NEWS_IMPORTANCE_CODE,
    "news_topic_kind": NEWS_TOPIC_KIND_CODE,
    "news_trend_level": NEWS_TREND_LEVEL_CODE,
    "news_image_state": NEWS_IMAGE_STATE_CODE,
    "kw_category_type": KW_CATEGORY_TYPE_CODE,
    "kw_market": KW_MARKET_CODE,
    "kw_pos": KW_POS_CODE,
    "kw_language": KW_LANGUAGE_CODE,
    "kw_theme": KW_THEME_CODE,
}

# code -> label per domain (int keys)
CODE_MAPS: dict[str, dict[int, str]] = {
    domain: {code: label for label, code in mapping.items()}
    for domain, mapping in LABEL_MAPS.items()
}

REGIME_LABEL: dict[int, str] = CODE_MAPS["regime"]
SIDE_LABEL: dict[int, str] = CODE_MAPS["side"]
ACTION_LABEL: dict[int, str] = CODE_MAPS["action"]
NO_ACTION_REASON_LABEL: dict[int, str] = CODE_MAPS["no_action_reason"]
TREND_LABEL: dict[int, str] = CODE_MAPS["trend"]
SIGNAL_TYPE_LABEL: dict[int, str] = CODE_MAPS["signal_type"]
SIGNAL_SUB_TYPE_LABEL: dict[int, str] = CODE_MAPS["signal_sub_type"]
WEIGHTING_LABEL: dict[int, str] = CODE_MAPS["weighting"]
RANK_SIDE_LABEL: dict[int, str] = CODE_MAPS["rank_side"]
POOL_SIZE_LABEL: dict[int, str] = CODE_MAPS["pool_size"]
AGGREGATION_SRC_LABEL: dict[int, str] = CODE_MAPS["aggregation_src"]
STOCK_CHANGE_BUCKET_LABEL: dict[int, str] = CODE_MAPS["stock_change_bucket"]
PX_SPEED_LABEL: dict[int, str] = CODE_MAPS["px_speed"]
VOL_STATE_LABEL: dict[int, str] = CODE_MAPS["vol_state"]
BOARD_LABEL: dict[int, str] = CODE_MAPS["board"]
SEC_OWNER_TYPE_LABEL: dict[int, str] = CODE_MAPS["sec_owner_type"]
SEC_OWNER_SUB_TYPE_LABEL: dict[int, str] = CODE_MAPS["sec_owner_sub_type"]
OPTION_TYPE_LABEL: dict[int, str] = CODE_MAPS["option_type"]
SKEW_TYPE_LABEL: dict[int, str] = CODE_MAPS["skew_type"]
CONTRACT_TYPE_LABEL: dict[int, str] = CODE_MAPS["contract_type"]
SEC_TYPE_LABEL: dict[int, str] = CODE_MAPS["sec_type"]
SRC_TYPE_LABEL: dict[int, str] = CODE_MAPS["src_type"]
ATTRIBUTION_TYPE_LABEL: dict[int, str] = CODE_MAPS["attribution_type"]
TRADE_SIDE_LABEL: dict[int, str] = CODE_MAPS["trade_side"]
TRAINING_STAGE_LABEL: dict[int, str] = CODE_MAPS["training_stage"]
HOLIDAY_KIND_LABEL: dict[int, str] = CODE_MAPS["holiday_kind"]
HOLIDAY_NAME_LABEL: dict[int, str] = CODE_MAPS["holiday_name"]
CODE_SCOPE_LABEL: dict[int, str] = CODE_MAPS["code_scope"]
EXT_RESOURCE_LABEL: dict[int, str] = CODE_MAPS["ext_resource"]
EXT_HTTP_SOURCE_LABEL: dict[int, str] = CODE_MAPS["ext_http_source"]
EXT_LLM_PROVIDER_LABEL: dict[int, str] = CODE_MAPS["ext_llm_provider"]
SECRET_TYPE_LABEL: dict[int, str] = CODE_MAPS["secret_type"]
SECRET_SUB_TYPE_LABEL: dict[int, str] = CODE_MAPS["secret_sub_type"]
LLM_MODALITY_LABEL: dict[int, str] = CODE_MAPS["llm_modality"]
DB_INSTANCE_LABEL: dict[int, str] = CODE_MAPS["db_instance"]
DB_REPLICATION_STATE_LABEL: dict[int, str] = CODE_MAPS["db_replication_state"]
BACKUP_MODE_LABEL: dict[int, str] = CODE_MAPS["backup_mode"]
BACKUP_STATUS_LABEL: dict[int, str] = CODE_MAPS["backup_status"]
DB_WRITE_FLAG_LABEL: dict[int, str] = CODE_MAPS["db_write_flag"]
ANALYSIS_CACHE_KIND_LABEL: dict[int, str] = CODE_MAPS["analysis_cache_kind"]
PORTFOLIO_TYPE_LABEL: dict[int, str] = CODE_MAPS["portfolio_type"]
PORTFOLIO_SUB_TYPE_LABEL: dict[int, str] = CODE_MAPS["portfolio_sub_type"]
ROOF_FLOOR_METHOD_LABEL: dict[int, str] = CODE_MAPS["roof_floor_method"]
KERNEL_STATE_LABEL: dict[int, str] = CODE_MAPS["kernel_state"]
EXTREME_LEG_LABEL: dict[int, str] = CODE_MAPS["extreme_leg"]
RF_REBOUND_OUTCOME_LABEL: dict[int, str] = CODE_MAPS["rf_rebound_outcome"]
RESEARCH_LOGIC_LABEL: dict[int, str] = CODE_MAPS["research_logic"]
PROMPT_TYPE_LABEL: dict[int, str] = CODE_MAPS["prompt_type"]
AGENT_CONTEXT_KIND_LABEL: dict[int, str] = CODE_MAPS["agent_context_kind"]
LANGGRAPH_TYPE_LABEL: dict[int, str] = CODE_MAPS["langgraph_type"]
SEARCH_TABLE_LABEL: dict[int, str] = CODE_MAPS["search_table"]
NEWS_CATEGORY_LABEL: dict[int, str] = CODE_MAPS["news_category"]
NEWS_TYPE_LABEL: dict[int, str] = CODE_MAPS["news_type"]
PROVIDER_TYPE_LABEL: dict[int, str] = CODE_MAPS["provider_type"]
NEWS_IMPORTANCE_LABEL: dict[int, str] = CODE_MAPS["news_importance"]
NEWS_TOPIC_KIND_LABEL: dict[int, str] = CODE_MAPS["news_topic_kind"]
NEWS_TREND_LEVEL_LABEL: dict[int, str] = CODE_MAPS["news_trend_level"]

# Display order for responses that list a domain's vocabulary —
# pool_size deliberately NOT in code order here: API/UI lists keep the
# historical TEXT presentation order (alphabetical) so the contract the
# UI already renders is unchanged.
LABEL_ORDER: dict[str, tuple[str, ...]] = {
    "regime": tuple(REGIME_CODE),
    "side": tuple(SIDE_CODE),
    "action": tuple(ACTION_CODE),
    "oracle_action": tuple(ORACLE_ACTION_CODE),
    "no_action_reason": tuple(NO_ACTION_REASON_CODE),
    "trend": tuple(TREND_CODE),
    "signal_type": tuple(SIGNAL_TYPE_CODE),
    "signal_sub_type": tuple(SIGNAL_SUB_TYPE_CODE),
    "weighting": tuple(WEIGHTING_CODE),
    "rank_side": tuple(RANK_SIDE_CODE),
    "pool_size": ("all", "large", "mid", "small"),
    # aggregation_src keeps the Margin Trends category chip order (all /
    # etf / stock) — the pre-existing MarginCategory presentation; index
    # is reserved and lists last
    "aggregation_src": ("all", "etf", "stock", "index"),
    "pair_grain": ("index", "industry"),
    "portfolio_mode": ("singleton", "pairs", "multi"),
    "portfolio_category": ("debt_treasury", "debt_credit",
                           "equity_defensive", "equity_high_vol"),
    "training_stage": tuple(TRAINING_STAGE_CODE),
    "holiday_kind": tuple(HOLIDAY_KIND_CODE),
    "holiday_name": tuple(HOLIDAY_NAME_CODE),
    "code_scope": tuple(CODE_SCOPE_CODE),
    # code order is the semantic + presentation order (drop tail ->
    # rise tail), so the plain dict tuple IS the display order here
    "stock_change_bucket": tuple(STOCK_CHANGE_BUCKET_CODE),
    "px_speed": ("sharp_dn", "slow_dn", "flat", "slow_up", "sharp_up"),
    "vol_state": ("shrink", "normal", "heavy"),
    "spread_verdict": ("stretched_low", "neutral", "stretched_high"),
    "ma_alignment": ("bearish", "mixed", "bullish"),
    "ohlcv_input": ("ohlcv", "close_volume", "ohlc_only", "close_only"),
    "valuation_type": ("pe", "spread_treasury", "spread_policy"),
    "valuation_sub_type": ("level",),
    "valuation_horizon": ("1y", "2y", "3y", "5y"),
    "valuation_side": ("cheap", "expensive"),
    "valuation_target": ("curve", "underlying"),
    "risk_type": ("margin",),
    "risk_sub_type": ("balance",),
    "risk_horizon": ("1y", "2y", "3y", "5y"),
    "risk_side": ("high", "low"),
    "risk_target": ("curve", "underlying"),
    "trend_regime_type": ("trend_regimes", "ma_chain_alignment"),
    "trend_regime_sub_type": ("trend", "regime", "alignment"),
    "board": ("MAIN", "STAR", "GEM", "BSE"),
    "sec_owner_type": tuple(SEC_OWNER_TYPE_CODE),
    "sec_owner_sub_type": tuple(SEC_OWNER_SUB_TYPE_CODE),
    "holder_list_type": tuple(HOLDER_LIST_TYPE_CODE),
    "stock_report_dividend_kind": tuple(STOCK_REPORT_DIVIDEND_KIND_CODE),
    "option_type": ("CALL", "PUT"),
    "skew_type": ("oi_moneyness", "iv_smile", "greek_delta",
                  "greek_gamma", "greek_vega"),
    "contract_type": ("index", "bond"),
    "macro_type": ("gold", "silver", "nat_gas", "crude_oil", "btc", "eth"),
    "asset_class": ("precious_metal", "energy", "crypto"),
    "macro_source": ("macro_daily", "us_index", "us_treasury", "us_short_rate",
                     "debt_omo", "debt_repo", "debt_outright_repo", "debt_mlf",
                     "debt_lpr"),
    # code order is the semantic order (family → rating; ascending maturity)
    "credit_curve": tuple(CREDIT_CURVE_CODE),
    "bond_tenor": tuple(BOND_TENOR_CODE),
    "credit_rating": tuple(CREDIT_RATING_CODE),
    "cds_index": tuple(CDS_INDEX_CODE),
    "sec_type": ("etf", "index", "stock"),
    "src_type": tuple(SRC_TYPE_CODE),
    "attribution_type": ("equal", "trading_amt"),
    "trade_side": ("BUY", "SELL"),
    "forecast_direction": ("down", "up"),
    "kernel_state": ("inactive", "gate", "amplify", "nullify"),
    "ext_resource": tuple(EXT_RESOURCE_CODE),
    "ext_http_source": tuple(EXT_HTTP_SOURCE_CODE),
    "ext_llm_provider": tuple(EXT_LLM_PROVIDER_CODE),
    "secret_type": tuple(SECRET_TYPE_CODE),
    "secret_sub_type": tuple(SECRET_SUB_TYPE_CODE),
    "llm_modality": tuple(LLM_MODALITY_CODE),
    "db_instance": tuple(DB_INSTANCE_CODE),
    "db_replication_state": tuple(DB_REPLICATION_STATE_CODE),
    "db_write_flag": tuple(DB_WRITE_FLAG_CODE),
    "db_stmt_kind": tuple(DB_STMT_KIND_CODE),
    "backup_mode": tuple(BACKUP_MODE_CODE),
    "backup_status": tuple(BACKUP_STATUS_CODE),
    "non_daily_state": tuple(NON_DAILY_STATE_CODE),
    "non_daily_run_state": tuple(NON_DAILY_RUN_STATE_CODE),
    "non_daily_chunk_state": tuple(NON_DAILY_CHUNK_STATE_CODE),
    "orchestration_plan_state": tuple(ORCHESTRATION_PLAN_STATE_CODE),
    "orchestration_plan_basis": tuple(ORCHESTRATION_PLAN_BASIS_CODE),
    "caution_source": tuple(CAUTION_SOURCE_CODE),
    "caution_severity": tuple(CAUTION_SEVERITY_CODE),
    "service_command": tuple(SERVICE_COMMAND_CODE),
    "progress_phase": tuple(PROGRESS_PHASE_CODE),
    "progress_state": tuple(PROGRESS_STATE_CODE),
    "cache_watchdog_state": tuple(CACHE_WATCHDOG_STATE_CODE),
    "host_health_mode": tuple(HOST_HEALTH_MODE_CODE),
    "analysis_cache_kind": tuple(ANALYSIS_CACHE_KIND_CODE),
    "portfolio_type": tuple(PORTFOLIO_TYPE_CODE),
    "portfolio_sub_type": tuple(PORTFOLIO_SUB_TYPE_CODE),
    "roof_floor_method": tuple(ROOF_FLOOR_METHOD_CODE),
    "extreme_leg": tuple(EXTREME_LEG_CODE),
    "rf_rebound_outcome": tuple(RF_REBOUND_OUTCOME_CODE),
    "rf_leg_side": tuple(RF_LEG_SIDE_CODE),
    "rf_speed_state": tuple(RF_SPEED_STATE_CODE),
    "rf_relief_state": tuple(RF_RELIEF_STATE_CODE),
    "research_logic": tuple(RESEARCH_LOGIC_CODE),
    "prompt_type": tuple(PROMPT_TYPE_CODE),
    "agent_context_kind": tuple(AGENT_CONTEXT_KIND_CODE),
    "langgraph_type": tuple(LANGGRAPH_TYPE_CODE),
    "agent_step_type": tuple(AGENT_STEP_TYPE_CODE),
    "agent_child_kind": tuple(AGENT_CHILD_KIND_CODE),
    "search_table": tuple(SEARCH_TABLE_CODE),
    "news_category": tuple(NEWS_CATEGORY_CODE),
    "news_type": tuple(NEWS_TYPE_CODE),
    "provider_type": tuple(PROVIDER_TYPE_CODE),
    "fin_dict_polarity": tuple(FIN_DICT_POLARITY_CODE),
    "news_scope_kind": tuple(NEWS_SCOPE_KIND_CODE),
    "news_source_class": tuple(NEWS_SOURCE_CLASS_CODE),
    "news_importance": tuple(NEWS_IMPORTANCE_CODE),
    "news_topic_kind": tuple(NEWS_TOPIC_KIND_CODE),
    "news_trend_level": tuple(NEWS_TREND_LEVEL_CODE),
    "news_image_state": tuple(NEWS_IMAGE_STATE_CODE),
    "kw_category_type": tuple(KW_CATEGORY_TYPE_CODE),
    "kw_market": tuple(KW_MARKET_CODE),
    "kw_pos": tuple(KW_POS_CODE),
    "kw_language": tuple(KW_LANGUAGE_CODE),
    "kw_theme": tuple(KW_THEME_CODE),
}


def code_labels(domain: str) -> np.ndarray:
    """Labels of ``domain`` as an object ndarray INDEXED BY CODE.

    The decode table for :func:`decode_codes` — one allocation per call
    is fine (2-4 labels per domain).
    """
    mapping = LABEL_MAPS[domain]
    return np.asarray(mapping, dtype=object)[
        np.argsort(np.fromiter(mapping.values(), dtype=np.int64))
    ]


def decode_codes(codes, domain: str) -> np.ndarray:
    """Host int-code array -> object ndarray of labels (host numpy only).

    The write/display boundary decode. ``codes`` must already be a RAW
    host ndarray (unwrap proxies via ``host_array`` first — the repo
    boundary rule); an out-of-range code raises IndexError (fail fast —
    the only valid codes are 0..len-1, no missing sentinel exists for
    these NOT NULL columns).
    """
    return code_labels(domain)[np.asarray(codes)]

