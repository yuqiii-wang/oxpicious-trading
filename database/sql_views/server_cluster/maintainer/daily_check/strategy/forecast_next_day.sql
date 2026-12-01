-- Daily data check — strategy_daily step 2 (strategy.forecast_next_day):
-- the forecast register's max(anchor_date) per index code vs that code's
-- own OHLCV close frontier. anchor_date is "the REAL bar date the forecast
-- is anchored on (the code's latest OHLCV close)" and the module's own
-- incremental rule is anchor == horizon (fetch_existing_anchors: a code
-- whose registered anchor matches its close horizon is skipped) — so a
-- lagging anchor means the nightly forecast pass stopped.
-- SCOPE: every index code the pipeline itself forecasts — the SAME
-- admission, read off the bars table here (no stored list: the
-- pipeline's scope is its passed --codes argument, the sec_type's
-- universe by default since 2026-11-29): the codes with at least
-- min_closes clean-close rows (the pipeline's OHLC-estimated-row
-- exclusion + its sigma-ladder floor — a younger code is skipped by the
-- pipeline and must not alarm here). 1-day slack for the staggered bar
-- arrival (a code whose newest bar lands after the nightly pass is
-- anchored by the next one), beyond that the pass stopped.
-- Serves strategy.forecast_next_day (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per stale code).
-- args: min_closes: value int — the sigma ladder's minimum close count
--   (strategy.forecast_next_day RETURNS_WINDOW + 1)
WITH frontier AS (
    SELECT b.code, MAX(b.date) AS frontier_date
    FROM stats.index_basic_stats b
    WHERE b.close IS NOT NULL
      AND COALESCE(b.is_ohl_estimated, FALSE) = FALSE
    GROUP BY b.code
    HAVING COUNT(*) >= {{min_closes}}::int
),
built AS (
    SELECT code, MAX(anchor_date) AS latest_date
    FROM strategy.forecast_next_day
    WHERE sec_type = 1   -- smallint label code: 1 = index
    GROUP BY code
)
SELECT f.code::text AS code, c.latest_date, f.frontier_date
FROM frontier f
LEFT JOIN built c ON c.code = f.code
WHERE c.latest_date IS NULL
   OR c.latest_date < f.frontier_date - INTERVAL '1 day'
