-- Valuation monthly gate (analysis/analysis_signals/valuation_monthly) — the TRACKED
-- rules fingerprints of the requested valuation types, as captured by
-- the LAST successful monthly pass (analysis_signals.valuation_rule_state;
-- written only by this gate after a successful child run — the
-- nightly-synced mirrors cannot date a rule definition). A type with
-- no row here has no baseline yet: the gate establishes one under the
-- current rules (the force branch). Executed by
-- analysis/analysis_signals/valuation_monthly/state.py (RuleStateStore.stored_fingerprints).
-- args:
--   valuation_types: value smallint[] — the tracked types'
--                    static.label_dim 'valuation_type' codes
    SELECT valuation_type,
           rules_fingerprint
    FROM analysis_signals.valuation_rule_state
    WHERE valuation_type = ANY({{valuation_types}}::smallint[])
    ORDER BY valuation_type
