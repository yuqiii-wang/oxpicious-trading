-- ============================================================================
--  Valuation RULE STATE — the monthly premium-curve rules-review pass's
--  tracking state (2026-12-08, user-directed "two tasks, nightly is for
--  new one daily value incremental by constant static rules, while
--  monthly is for review rules and history performance").
--  Table: analysis_signals.valuation_rule_state
--    PK: (valuation_type)
--
--  ONE ROW PER VALUATION TYPE the monthly pass tracks: the sha256
--  FINGERPRINT of the rule definition its curve history was last rebuilt
--  under — the rule document (the analysis_signals.valuation_rules.rules shape:
--  curve / reading / evaluation) plus the substrate constants the curve
--  is computed from (the benchmark legs, the trailing-rank windows, the
--  rules version).
--
--  WHY A SEPARATE TABLE: the mirrors of the rule definition
--  (analysis_signals.valuation_rules.rules; the run rows' rule_params) are
--  rewritten by the NIGHTLY run on every pass, so they always carry the
--  current definition and cannot tell whether the definition CHANGED
--  since the last monthly review. This table is written ONLY by the
--  monthly gate (analysis.analysis_signals.valuation_monthly, after a successful child
--  run) — its stored fingerprint is the "as of the last monthly pass"
--  image the gate diffs the current definition against: changed → the
--  pass reruns the FULL history performance (--force, purge + rebuild of
--  that type's valuation scope); unchanged → the pass runs incremental.
--
--  valuation_type — static.label_dim 'valuation_type' (0 pe /
--  1 spread_treasury / 2 spread_policy / 3 pe_ratio / 4
--  equity_bond_premium / 5 bond_equity_premium). Any type may be
--  tracked; the monthly pass tracks the two premium types.
--
--  POPULATION: analysis.analysis_signals.valuation_monthly (the gate's post-run capture).
--  No other writer.
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis_signals.valuation_rule_state
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The rules-review tracking state of the monthly premium-valuation pass — one row per valuation type carrying the fingerprint of the rule documents and benchmark constants its curve history was last rebuilt under, so the monthly review can tell an adjusted valuation rule (equity-bond premium or bond-equity premium) from an unchanged one.
-- tags: valuation, 估值, rules review, 规则审查, fingerprint, 指纹, equity-bond premium, 股债性价比, bond-equity premium, 债股性价比, monthly review, 月度回顾, history performance, 历史表现, valuation type, 估值类型, rule document, 规则文档

CREATE TABLE IF NOT EXISTS analysis_signals.valuation_rule_state (
    valuation_type    SMALLINT         NOT NULL,  -- label code (static.label_dim 'valuation_type'): 0=pe 1=spread_treasury 2=spread_policy 3=pe_ratio 4=equity_bond_premium 5=bond_equity_premium

    -- The tracked fingerprint of the type's rule definition.
    rules_fingerprint TEXT             NOT NULL,

    updated_at         TIMESTAMPTZ  NOT NULL DEFAULT now(),

    CONSTRAINT pk_valuation_rule_state PRIMARY KEY (valuation_type)
);

COMMENT ON TABLE  analysis_signals.valuation_rule_state IS 'The rules-review tracking state of the monthly premium-curve pass (2026-12-08, user-directed: the nightly valuation run adds new daily values incrementally under the rules as they stand, the MONTHLY pass reviews the rules and the history performance). One row per valuation type: the sha256 fingerprint of the rule definition its curve history was last rebuilt under — the rule document plus the substrate constants the curve is computed from. The monthly gate (analysis.analysis_signals.valuation_monthly) diffs the current definition against it: changed = the rules were adjusted, the pass reruns the full history performance; unchanged = the pass runs incremental. The nightly run never writes it (the nightly-synced mirrors cannot date a definition).';
COMMENT ON COLUMN analysis_signals.valuation_rule_state.valuation_type    IS 'The VALUATION TYPE as its static.label_dim (''valuation_type'' domain) SMALLINT code — WHICH valuation measure''s rule definition this row tracks: 0 = pe, 1 = spread_treasury, 2 = spread_policy, 3 = pe_ratio, 4 = equity_bond_premium, 5 = bond_equity_premium. Any type may be tracked; the monthly pass tracks the two premium types.';
COMMENT ON COLUMN analysis_signals.valuation_rule_state.rules_fingerprint IS 'The tracked fingerprint of the type''s rule definition: sha256 hex over the canonical JSON of the rule document (the analysis_signals.valuation_rules.rules shape — curve / reading / evaluation) plus the substrate constants the curve is computed from (the premium benchmark legs, the trailing-rank windows, the rules version). Written by the monthly gate after a successful child run; a failed run leaves the previous fingerprint standing (the next pass re-decides).';
COMMENT ON COLUMN analysis_signals.valuation_rule_state.updated_at        IS 'Last write (the monthly gate''s post-run capture).';
