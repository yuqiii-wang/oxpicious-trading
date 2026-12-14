-- Daily data check — strategy_daily steps 4 / 6 (important stocks):
-- active strategy_identity end_date per covered important stock vs that
-- stock's own bars frontier in stats.stock_basic_stats (1-day slack).
-- Scope derived dynamically from stats.sec_importance_ranks (sec_type=2,
-- importance_rank <= 1) — never a hardcoded stock list.
-- args:
--   strategy_name: value text — the nightly stock strategy_name
WITH frontier AS (
    SELECT b.code, MAX(b.date) AS frontier_date
    FROM stats.stock_basic_stats b
    JOIN stats.sec_importance_ranks r
      ON r.code = b.code AND r.sec_type = 2 AND r.importance_rank <= 1
    WHERE b.close IS NOT NULL
    GROUP BY b.code
),
built AS (
    SELECT i.code, MAX(i.end_date) AS latest_date
    FROM strategy.strategy_identity i
    WHERE i.strategy_name = {{strategy_name}}::text
      AND i.sec_type = 'stock'
      AND i.is_active
    GROUP BY i.code
)
SELECT b.code::text AS code, c.latest_date, b.frontier_date
FROM built c
JOIN frontier b ON b.code = c.code
WHERE c.latest_date < b.frontier_date - INTERVAL '1 day'
