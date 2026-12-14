-- Daily data check — strategy_daily step 5 (important stocks forecast):
-- strategy.forecast_next_day max(anchor_date) per important stock vs its
-- stats.stock_basic_stats clean-close frontier (1-day slack).
-- Scope derived dynamically from stats.sec_importance_ranks (sec_type=2,
-- importance_rank <= 1) with COUNT(*) >= min_closes.
-- args:
--   min_closes: value int — sigma ladder floor (RETURNS_WINDOW + 1 = 21)
WITH frontier AS (
    SELECT b.code, MAX(b.date) AS frontier_date
    FROM stats.stock_basic_stats b
    JOIN stats.sec_importance_ranks r
      ON r.code = b.code AND r.sec_type = 2 AND r.importance_rank <= 1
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
