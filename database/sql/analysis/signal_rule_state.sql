-- ============================================================================
--  Signal RULE STATE — the monthly analysis-signal rules-review pass's
--  tracking state (2026-12-08, user-directed "study the mechanism of
--  analysis signal rules and history performance, set up a monthly task
--  to run to fine tune rules as a monthly task, that will check if rules
--  hold or need to adjust, and if adjusted, need to rerun history
--  performance, otherwise that if rules are unchanged not even for
--  params, then run performance history only incremental by month").
--  Table: analysis.signal_rule_state
--    PK: (signal_type)
--
--  ONE ROW PER SIGNAL FAMILY the monthly pass tracks (the
--  analysis_signals registry's 17 families): the sha256 FINGERPRINT of
--  the rule definition its signal rules + history performance were last
--  rebuilt under — the family's config constants (its own grid/gate
--  constants plus the shared ones), its engine + fetch code, the shared
--  measurement machinery (rule_base / evaluation / reject / the no-action
--  overlay / the trends classifier) and the rules version.
--
--  WHY A SEPARATE TABLE: the mirrors of the rule definition
--  (signal_rules.rule_params, the history rows) are rewritten by the
--  NIGHTLY analysis_signals run, whose incremental skip is horizon-based
--  only — it never dates a definition change, so no mirror can tell
--  whether the rule CHANGED since the last monthly review. This table is
--  written ONLY by the monthly gate (analysis.signals_monthly, after a
--  successful child run) — its stored fingerprint is the "as of the last
--  monthly pass" image the gate diffs the current definition against:
--  changed → the pass reruns that family's FULL history performance
--  (--force, purge + rebuild of the family's scopes); unchanged → the
--  pass runs incremental.
--
--  signal_type — static.label_dim 'signal_type' (0 mov_rsi / 1 bollinger /
--  2 ma_cross / 5 momentum / 6 rf_break /
--  7 hedge_pairs / 8 hp_rsi retired / 9 rebound / 10 macd /
--  11 crowdedness / 12 volatility / 13 news_wash retired / 14 debt_rf /
--  15 vwap / 16 mfi / 17 cmf / 18 ad / 19 seesaw; 3 options_wall /
--  4 options_vix retired 2026-12-09). Any family may be
--  tracked; the monthly pass tracks the registry's 15 live families.
--
--  POPULATION: analysis.signals_monthly (the gate's post-run capture).
--  No other writer.
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis.signal_rule_state
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The rules-review tracking state of the monthly analysis-signal pass — one row per signal family carrying the fingerprint of the rule definition its signal rules and history performance were last rebuilt under, so the monthly review can tell an adjusted family rule from an unchanged one.
-- tags: signal rules, 信号规则, rules review, 规则审查, fingerprint, 指纹, history performance, 历史表现, signal family, 信号族, monthly review, 月度回顾, short-term movs, 短线走势

CREATE TABLE IF NOT EXISTS analysis.signal_rule_state (
    signal_type       SMALLINT         NOT NULL,  -- label code (static.label_dim 'signal_type'): 0=mov_rsi 1=bollinger 2=ma_cross 5=momentum 6=rf_break 7=hedge_pairs 9=rebound 10=macd 11=crowdedness 12=volatility 15=vwap 16=mfi 17=cmf 18=ad 19=seesaw (3/4 the retired options families)

    -- The tracked fingerprint of the family's rule definition.
    rules_fingerprint TEXT             NOT NULL,

    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT now(),

    CONSTRAINT pk_signal_rule_state PRIMARY KEY (signal_type)
);

COMMENT ON TABLE  analysis.signal_rule_state IS 'The rules-review tracking state of the monthly analysis-signal pass (2026-12-08, user-directed: the nightly signals run adds new history incrementally under the rules as they stand, the MONTHLY pass reviews the rules and reruns the history performance of the ones that changed). One row per signal family: the sha256 fingerprint of the rule definition its signal rules + history performance were last rebuilt under — the family''s config constants (its own plus the shared gate/pool/reject bars), its engine + fetch code, the shared measurement machinery (rule_base / evaluation / reject / the no-action overlay / the trends classifier) and the rules version. The monthly gate (analysis.signals_monthly) diffs the current definition against it: changed = the rules were adjusted, the pass reruns that family''s full history performance; unchanged = the pass runs incremental. The nightly run never writes it (its horizon-based skip cannot date a definition change).';
COMMENT ON COLUMN analysis.signal_rule_state.signal_type       IS 'The SIGNAL FAMILY as its static.label_dim (''signal_type'' domain) SMALLINT code — WHICH family''s rule definition this row tracks: 0 = mov_rsi, 1 = bollinger, 2 = ma_cross, 5 = momentum, 6 = rf_break, 7 = hedge_pairs, 9 = rebound, 10 = macd, 11 = crowdedness, 12 = volatility, 15 = vwap, 16 = mfi, 17 = cmf, 18 = ad, 19 = seesaw (the analysis_signals registry''s 15 live families; 8 hp_rsi, 13 news_wash and 3 options_wall / 4 options_vix are retired, 14 debt_rf lives outside the registry). Any family may be tracked; the monthly pass tracks the registry''s live families.';
COMMENT ON COLUMN analysis.signal_rule_state.rules_fingerprint IS 'The tracked fingerprint of the family''s rule definition: sha256 hex over the canonical JSON of its config constants (the family-attributed grid/gate constants plus the shared ones), its engine + fetch module code and the shared measurement machinery (rule_base / evaluation / reject / the no-action overlay / the trends classifier), plus the rules version. Written by the monthly gate after a successful child run; a failed run leaves the previous fingerprint standing (the next pass re-decides).';
COMMENT ON COLUMN analysis.signal_rule_state.updated_at        IS 'Last write (the monthly gate''s post-run capture).';
