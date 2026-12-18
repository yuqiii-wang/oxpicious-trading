-- serves: GET /api/analysis/signals-audit/continuous (period=all
-- resolution) — the newest RUN-DATE year per kind at the scope: the
-- continuous audits are PERIOD-scoped (the separation shares cannot
-- re-aggregate across years), so an "all" request resolves to the
-- newest year of the picked kind's audit table.
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
SELECT 'valuation' AS kind,
       max(a.period)::int AS latest_period
FROM analysis_signals.valuation_audit a
WHERE a.sec_type = {{sec_type}}::smallint
UNION ALL
SELECT 'risks' AS kind,
       max(a.period)::int AS latest_period
FROM analysis_signals.risk_audit a
WHERE a.sec_type = {{sec_type}}::smallint
