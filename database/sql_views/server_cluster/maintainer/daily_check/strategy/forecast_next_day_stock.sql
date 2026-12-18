-- Daily data check — strategy_daily step 5 (watch-list stocks forecast):
-- strategy.forecast_next_day max(anchor_date) per WATCHED stock vs its
-- stats.stock_basic_stats clean-close frontier (1-day slack).
-- Scope (2026-12-16, user-directed "do selected run only from watch list"):
-- the DAILY forecast's own codes — strategy.watch_list rows of sec_type
-- stock, resolved at run time (the daily writers are step 4's tail hook,
-- narrowed to the watch list, and this step, --codes watch; a watched
-- stock outside the importance ranks is exactly what the reader chose to
-- follow, so no importance-rank admission here). The full important
-- universe is the SATURDAY strategy_weekend tier's contract (its
-- --codes important forecast step — audited by the tier job itself, not
-- this daily check), so a non-watched stock's anchor legitimately lags up
-- to a week and must not alarm here.
-- args:
--   min_closes: value int — sigma ladder floor (RETURNS_WINDOW + 1 = 21)
WITH frontier AS (
    SELECT b.code, MAX(b.date) AS frontier_date
    FROM stats.stock_basic_stats b
    JOIN strategy.watch_list wl
      ON wl.sec_type = 'stock' AND wl.code = b.code
    WHERE b.close IS NOT NULL
      AND COALESCE(b.is_ohl_estimated, FALSE) = FALSE
    GROUP BY b.code
    HAVING COUNT(*) >= {{min_closes}}::int
),
built AS (
    SELECT code, MAX(anchor_date) AS latest_date
    FROM strategy.forecast_next_day
    WHERE sec_type = 2
    GROUP BY code
)
SELECT f.code::text AS code, c.latest_date, f.frontier_date
FROM frontier f
LEFT JOIN built c ON c.code = f.code
WHERE c.latest_date IS NULL
   OR c.latest_date < f.frontier_date - INTERVAL '1 day'
