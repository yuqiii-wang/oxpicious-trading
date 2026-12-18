-- Daily data check — strategy_daily step 8 (debt next-day forecast):
-- strategy.forecast_next_day max(anchor_date) per WATCHED ChinaBond
-- curve×tenor series vs its analysis.debt_roof_floor_lines frontier (1-day
-- slack). Standard tenor vocabulary matches _common.code_scope.DEBT_*.
-- Scope (2026-12-16, user-directed "do selected run only from watch list"):
-- the DAILY forecast's own codes — strategy.watch_list rows of sec_type
-- debt, resolved at run time (the daily writers are step 7's tail hook,
-- narrowed to the watch list, and this step, --codes watch). The full
-- curve×tenor universe is the SATURDAY strategy_weekend tier's contract
-- (its debt forecast step — audited by the tier job itself, not this
-- daily check), so a non-watched series' anchor legitimately lags up to a
-- week and must not alarm here.
-- args:
--   min_closes: value int — sigma ladder floor (RETURNS_WINDOW + 1 = 21)
WITH frontier AS (
    SELECT l.curve || '_' || tl.label AS code,
           MAX(l.date) AS frontier_date
    FROM analysis.debt_roof_floor_lines l
    JOIN static.label_dim tl
      ON tl.domain = 'bond_tenor' AND tl.code = l.tenor
    JOIN strategy.watch_list wl
      ON wl.sec_type = 'debt'
     AND wl.code = l.curve || '_' || tl.label
    WHERE l.period = 60
      AND (
          (l.curve = 'cgb' AND tl.label IN ('1y', '5y', '10y', '30y', 'all', 'short', 'long'))
          OR (l.curve <> 'cgb' AND tl.label IN ('1y', '3y', '5y', '10y', 'all', 'short', 'long'))
      )
    GROUP BY l.curve || '_' || tl.label
    HAVING COUNT(*) >= {{min_closes}}::int
),
built AS (
    SELECT code, MAX(anchor_date) AS latest_date
    FROM strategy.forecast_next_day
    WHERE sec_type = 4
    GROUP BY code
)
SELECT f.code::text AS code, c.latest_date, f.frontier_date
FROM frontier f
LEFT JOIN built c ON c.code = f.code
WHERE c.latest_date IS NULL
   OR c.latest_date < f.frontier_date - INTERVAL '1 day'
