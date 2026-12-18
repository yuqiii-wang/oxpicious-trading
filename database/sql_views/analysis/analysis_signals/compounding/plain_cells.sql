-- The COMPOUNDING pass's TWIN BEARERS (2026-12-15): the scope's PLAIN
-- trading cells — is_valid TRUE, standalone tier, NOT is_compounding —
-- the only rows a co-fire twin is written beside. Carries each cell's
-- gate BAR constants (rule_params.gate) for the twin's own verdict; the
-- rule itself (rule_entry + rule_params) is copied by the INSERT …
-- SELECT write (sql_writes …/compounding/insert_twins.sql) at write
-- time, never moved through the pass.
-- Serves analysis/analysis_signals/compounding/fetch.py
-- (CompoundingFetch.plain_cells).
-- args:
--   sec_type: value smallint — the scope's sec_type code
--   codes: value text[] — the sorted scope codes
SELECT r.code,
       r.signal_type::int AS signal_type,
       r.signal_sub_type::int AS signal_sub_type,
       r.trend::int AS trend,
       r.regime_state::int AS regime_state,
       r.action::int AS action,
       r.rule_params->'gate' AS gate
FROM analysis_signals.signal_rules r
WHERE r.sec_type = {{sec_type}}
  AND r.code = ANY({{codes}}::text[])
  AND r.is_valid
  AND NOT r.is_in_portfolio
  AND NOT r.is_compounding
