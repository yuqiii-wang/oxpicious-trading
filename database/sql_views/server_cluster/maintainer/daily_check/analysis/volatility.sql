-- Daily data check — analysis_daily step 8 (analysis.volatility):
-- analysis.volatility (sec_type = index) per index code vs that code's
-- own bars frontier.
-- SCOPE: every index code the panel itself builds — the SAME admission,
-- read off the bars table here (no stored list: the pipeline's scope is
-- its passed --codes argument, its data-driven universe — the codes
-- with bars in stats.index_basic_stats — by default since 2026-11-29;
-- the 10 study indices before). 1-day slack for the staggered bar
-- arrival (about 310 of 523 index codes land their newest bar a day
-- late; the panel's per-code incremental plan fills it with the next
-- pass), beyond that the nightly pass did not extend the code — the
-- volatility signal family reads this panel.
-- Serves analysis.volatility (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per stale code).
-- args: none
WITH frontier AS (
    SELECT b.code, MAX(b.date) AS frontier_date
    FROM stats.index_basic_stats b
    GROUP BY b.code
),
built AS (
    SELECT code, MAX(date) AS latest_date
    FROM analysis.volatility
    WHERE sec_type = 1
    GROUP BY code
)
SELECT f.code::text AS code, c.latest_date, f.frontier_date
FROM frontier f
LEFT JOIN built c ON c.code = f.code
WHERE c.latest_date IS NULL OR c.latest_date < f.frontier_date - INTERVAL '1 day'
