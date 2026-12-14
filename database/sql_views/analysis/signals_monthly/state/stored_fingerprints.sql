-- Signals monthly gate (analysis/signals_monthly) — the TRACKED rules
-- fingerprints of the requested signal families, as captured by the
-- LAST successful monthly pass (analysis.signal_rule_state; written
-- only by this gate after a successful child run — the nightly-synced
-- mirrors cannot date a rule definition). A family with no row here
-- has no baseline yet: the gate establishes one under the current
-- rules (the force branch). Executed by
-- analysis/signals_monthly/state.py (RuleStateStore.stored_fingerprints).
-- args:
--   signal_types: value smallint[] — the tracked families'
--                 static.label_dim 'signal_type' codes
    SELECT signal_type,
           rules_fingerprint
    FROM analysis.signal_rule_state
    WHERE signal_type = ANY({{signal_types}}::smallint[])
    ORDER BY signal_type
