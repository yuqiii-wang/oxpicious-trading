-- Daily data check — strategy_daily step 2 (strategy.forecast_next_day):
-- the forecast register's max(anchor_date) per WATCHED index code vs that
-- code's own OHLCV close frontier. anchor_date is "the REAL bar date the
-- forecast is anchored on (the code's latest OHLCV close)" and the module's
-- own incremental rule is anchor == horizon (fetch_existing_anchors: a code
-- whose registered anchor matches its close horizon is skipped) — so a
-- lagging anchor means the nightly forecast pass stopped.
-- SCOPE (2026-12-16, user-directed "do selected run only from watch list"):
-- the DAILY forecast's own codes — the writers are step 1's tail hook
-- (narrowed to strategy.watch_list) and this step (--codes watch), so the
-- admission here is the watch list itself, resolved at run time (no stored
-- list). The FULL index universe is the SATURDAY strategy_weekend tier's
-- contract (its strategy.forecast_next_day step, plain incremental —
-- audited by the tier job itself, not this daily check), so a non-watched
-- code's anchor legitimately lags up to a week and must not alarm here.
-- The check reads the ANCHOR only: a PROVISIONAL decision
-- (model_config.inputs_through behind its anchor_date — made while the
-- analysis_signals step lagged the bar, an evening UI run) carries the
-- right anchor and passes here by design; the chain's ordering
-- (analysis.analysis_signals is a dependent_prev_task of both strategy
-- services) is what keeps the nightly rows non-provisional, and the page
-- flags the rest. params.min_closes (21) mirrors the module's sigma-ladder
-- floor (strategy.forecast_next_day RETURNS_WINDOW + 1): a younger watched
-- code is skipped by the pipeline and must not alarm — update the two
-- together. An EMPTY watch list checks nothing (zero rows = pass).
-- args: min_closes: value int — the sigma ladder's minimum close count
--   (strategy.forecast_next_day RETURNS_WINDOW + 1)
WITH frontier AS (
    SELECT b.code, MAX(b.date) AS frontier_date
    FROM stats.index_basic_stats b
    JOIN strategy.watch_list wl
      ON wl.sec_type = 'index' AND wl.code = b.code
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
