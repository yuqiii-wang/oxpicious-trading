-- The managed PORTFOLIO codes of a sec_type — the LIGHT roster read:
-- the DISTINCT code dimension of the census's own source table
-- (analysis_signals.portfolio_signal_rules, one row per PORTFOLIO
-- RULE — code x portfolio_sub_type since the 2026-10-25 split —
-- DISTINCT here so a pair running both rules lists its code ONCE).
-- No per-row census probes (the heavy view's n_valid SubPlan +
-- latest_event LATERAL + label decodes): the no-match empty-state
-- hint of the shared portfolio-signal component reads ONLY the
-- codes, so it serves from this single small-table pass and the
-- heavy census (portfolio_roster.sql) stays for genuine consumers.
-- The WHERE predicates ride as one fragment (sec_type always — the
-- filter rides idx_portfolio_signal_rules_type).
-- Serves GET /api/live-data/trading-signals/portfolio-codes.
-- args:
--   sec_predicates: fragment — the WHERE predicate list (predicates.join(" AND "))
SELECT DISTINCT p.code
     FROM analysis_signals.portfolio_signal_rules p
     WHERE {{sec_predicates}}
     ORDER BY p.code
