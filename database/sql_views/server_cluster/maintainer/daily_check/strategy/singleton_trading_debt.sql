-- Daily data check — strategy_daily steps 7 / 9 (debt singleton & oracle):
-- active strategy_identity end_date per covered debt curve×tenor vs its
-- analysis.debt_roof_floor_lines (period 60) frontier (1-day slack).
-- args:
--   strategy_name: value text — the nightly debt strategy_name
WITH frontier AS (
    SELECT l.curve || '_' || tl.label AS code,
           MAX(l.date) AS frontier_date
    FROM analysis.debt_roof_floor_lines l
    JOIN static.label_dim tl
      ON tl.domain = 'bond_tenor' AND tl.code = l.tenor
    WHERE l.period = 60
    GROUP BY l.curve || '_' || tl.label
),
built AS (
    SELECT i.code, MAX(i.end_date) AS latest_date
    FROM strategy.strategy_identity i
    WHERE i.strategy_name = {{strategy_name}}::text
      AND i.sec_type = 'debt'
      AND i.is_active
    GROUP BY i.code
)
SELECT b.code::text AS code, c.latest_date, b.frontier_date
FROM built c
JOIN frontier b ON b.code = c.code
WHERE c.latest_date < b.frontier_date - INTERVAL '1 day'
