-- Non-daily check — oracle_signals coverage vs the action frontier:
-- the newest action row the oracle table carries over its WHOLE universe
-- versus the bars frontier. A 5-bar-window candidate needs its 2
-- right-side bars, and the one-action selection can place the frontier
-- unit right up to the bars frontier, so the trail ends a few bars
-- short; the DAILY incremental (2026-11-21 — the former weekly tier +
-- gate retired) keeps it within the 20-day tolerance. A reading beyond
-- the tolerance means the nightly fire stopped writing (check the
-- arrangement board / the service_audit trail).
-- SCOPE: no stored code list — the universe the pipeline itself builds:
-- one probe row per enabled sec_type (index: every index code with a
-- close row, its data-driven universe since the 2026-11-28 widening;
-- debt: sec_type 4, the ChinaBond curve x tenor yield series since
-- 2026-11-30, its frontier the union of the two source tables the
-- pipeline reads — stats.debt_treasury + stats.debt_credit_curve). A
-- PER-CODE probe would false-alarm: a quiet code may legitimately sit
-- further than the tolerance from its last GENUINE extreme, so the
-- probe is the newest action across all codes (a dead pipeline freezes
-- it) — one row per scope, the label naming the scope.
-- Serves analysis.oracle_signals (NonDailyOps,
-- server_cluster/monitor/non_daily.py — the db_universe_coverage check).
-- args: none
WITH index_frontier AS (
    SELECT MAX(b.date) AS frontier_date
    FROM stats.index_basic_stats b
    WHERE b.close IS NOT NULL
),
index_coverage AS (
    SELECT MAX(o.date) AS built_date
    FROM analysis.oracle_signals o
    WHERE o.sec_type = 1
),
debt_frontier AS (
    SELECT GREATEST(
               (SELECT MAX(t.date) FROM stats.debt_treasury t),
               (SELECT MAX(c.date) FROM stats.debt_credit_curve c)
           ) AS frontier_date
),
debt_coverage AS (
    SELECT MAX(o.date) AS built_date
    FROM analysis.oracle_signals o
    WHERE o.sec_type = 4
)
SELECT 'all index codes'::text AS code, f.frontier_date, c.built_date
FROM index_frontier f
CROSS JOIN index_coverage c
WHERE c.built_date IS NULL
   OR c.built_date < f.frontier_date - INTERVAL '20 days'
UNION ALL
SELECT 'all debt curve tenors'::text AS code, f.frontier_date, c.built_date
FROM debt_frontier f
CROSS JOIN debt_coverage c
WHERE c.built_date IS NULL
   OR c.built_date < f.frontier_date - INTERVAL '20 days'
