-- Risks pipeline (analysis/analysis_signals/risks) — the EXCHANGE
-- scope's data-defined margin universe: every venue code with at least
-- one usable rz_balance row in analysis.exchange_margin_summary (the
-- scope word reads as THIS universe — never a stored venue list; the
-- margin_industry_universe precedent). Executed by
-- analysis/analysis_signals/risks/fetch.py.
-- args: none
SELECT DISTINCT e.exchange AS code
FROM analysis.exchange_margin_summary e
WHERE e.rz_balance IS NOT NULL
ORDER BY e.exchange
