-- Daily data check — analysis_daily step 5 (analysis.futures):
-- analysis.futures_ext table-wide max(date) vs the ANALYZABLE
-- stats.futures_identity frontier — the SAME admission the module's
-- fetch_futures_identity_dates uses (an underlying data point must
-- exist: an index close in stats.index_basic_stats for the
-- contract_type, or a stats.debt_treasury row for the bond type).
-- The plain table-wide MAX(date) frontier included the offshore
-- CN/MCA identity rows whose underlying index series is never
-- downloaded, so their early-arriving dates leapt the frontier ahead
-- and false-alarmed (2026-11-21..30 recurring caution); the underlying
-- join drops them exactly the way the module drops them at its fetch
-- join. A gap means the nightly basis/correlation pass stopped writing.
-- contract_type codes resolve through static.label_dim (domain
-- 'contract_type', labels 'index' / 'bond') — no literal codes inline.
-- STRICT (0-day): the build fills from the identity dates in the same
-- nightly pass, compared at 07:00 the morning after.
-- Serves analysis.futures (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- table-wide row when stale).
-- args: none
WITH codes AS (
    SELECT
        MAX(code) FILTER (WHERE label = 'index') AS contract_index,
        MAX(code) FILTER (WHERE label = 'bond')  AS contract_bond
    FROM static.label_dim
    WHERE domain = 'contract_type'
),
frontier AS (
    SELECT MAX(i.date) AS frontier_date
    FROM stats.futures_identity i
    CROSS JOIN codes c
    LEFT JOIN stats.index_basic_stats u
      ON u.code = i.underlying_code AND u.date = i.date
    LEFT JOIN stats.debt_treasury t
      ON t.date = i.date
    WHERE (i.contract_type = c.contract_index AND u.close IS NOT NULL)
       OR (i.contract_type = c.contract_bond AND t.date IS NOT NULL)
)
SELECT *
FROM (
    SELECT NULL::text AS code,
           (SELECT MAX(date) FROM analysis.futures_ext) AS latest_date,
           (SELECT frontier_date FROM frontier) AS frontier_date
) t
WHERE t.latest_date IS NULL OR t.latest_date < t.frontier_date
