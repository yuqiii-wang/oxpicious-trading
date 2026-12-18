-- The SCOPED run's pre-wipe snapshot (2026-11-30, the hedge_pairs
-- DEBT-ONLY mode — run.py _scoped_rule_ids / _remap_registered_ids):
-- the EXISTING rule rows' ids of ONE (signal_type, codes, tier) scope
-- by cell identity (the signal_rules PK). The registered standalone
-- cells of the shared MARKET code are referenced by every industry
-- pair's portfolio rule through its signal_rule_ids array; a run that
-- re-registers those cells but does not rewrite the industry rows
-- snapshots the old ids here and remaps the references after its write.
-- PLAIN cells only (NOT is_compounding): a co-fire twin is an evidence
-- variant no portfolio group ever references.
-- args:
--   sec_type: value smallint — the family's sec_type code
--   signal_type: value smallint — the scope's signal_type code
--   tier_filter: fragment — the tier partition predicate built by the
--     caller (" AND is_in_portfolio" / " AND NOT is_in_portfolio" / "")
--   codes: value text[] — the scope's codes
SELECT signal_rule_id, code, signal_type, signal_sub_type, trend,
       regime_state, action, is_in_portfolio, is_valid
FROM analysis_signals.signal_rules
WHERE sec_type = {{sec_type}}
  AND signal_type = {{signal_type}}{{tier_filter}}
  AND NOT is_compounding
  AND code = ANY({{codes}})
