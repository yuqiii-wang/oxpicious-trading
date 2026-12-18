-- The COMPOUNDING pass's own freshness probe (2026-12-15 — the
-- family_freshness shape over the twins' tier): the scope's live twin
-- count in signal_rules beside the MAX measured data horizon (date) of
-- the twins' snapshots in history_signal_performance. The pass is
-- skipped when both reach the base frame's data horizon (a no-op
-- incremental run must not rewrite ~10^5 twin rows).
-- Serves analysis/analysis_signals/compounding/runner.py
-- (CompoundingPass.is_current).
-- args:
--   sec_type: value smallint — the scope's sec_type code
--   codes: value text[] — the requested codes
SELECT
    (SELECT count(*)
     FROM analysis_signals.signal_rules
     WHERE sec_type = {{sec_type}}
       AND is_compounding
       AND NOT is_in_portfolio
       AND code = ANY({{codes}})) AS rules_n,
    (SELECT max(date)
     FROM analysis_signals.history_signal_performance
     WHERE sec_type = {{sec_type}}
       AND is_compounding
       AND NOT is_in_portfolio
       AND code = ANY({{codes}})) AS built_date
