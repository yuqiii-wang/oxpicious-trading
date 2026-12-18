-- Incremental freshness check for one signal family's OWN tier
-- (NOT is_in_portfolio — standalone families AND portfolio
-- orchestrating rows own the FALSE tier; portfolio source-layer rows
-- ride is_in_portfolio = TRUE and must never mask a standalone
-- family's staleness). Reads the family's live rules count in
-- signal_rules alongside the MAX measured DATA horizon (date) in
-- history_signal_performance — never signal_rules.created_at::date
-- (a UTC wall-clock run on day T over T-1 data stamps created_at = T
-- and would falsely skip day T once T's bars land). PLAIN cells only
-- (NOT is_compounding, 2026-12-15): the co-fire twins are written by
-- the compounding pass after the family loop, never by the family —
-- a family's own freshness reads its own rows.
-- Serves analysis/analysis_signals/run.py family_is_current.
-- args:
--   sec_type: value smallint — the family's sec_type code
--   signal_type: value smallint — the family's signal_type code
--   codes: value text[] — the requested codes
SELECT
    (SELECT count(*)
     FROM analysis_signals.signal_rules
     WHERE sec_type = {{sec_type}}
       AND signal_type = {{signal_type}}
       AND NOT is_in_portfolio
       AND NOT is_compounding
       AND code = ANY({{codes}})) AS rules_n,
    (SELECT max(date)
     FROM analysis_signals.history_signal_performance
     WHERE sec_type = {{sec_type}}
       AND signal_type = {{signal_type}}
       AND NOT is_in_portfolio
       AND NOT is_compounding
       AND code = ANY({{codes}})) AS built_date
