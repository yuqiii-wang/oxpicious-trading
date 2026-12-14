-- Stage completeness — strategy/forecast_next_day:
-- strategy.forecast_next_day's max(anchor_date) per index code vs that
-- code's own OHLCV close frontier. Zero rows = complete; one gap row
-- (gap_code NOT NULL) per lagging code. anchor_date is "the REAL bar
-- date the forecast is anchored on (the code's latest OHLCV close)"
-- and the module's own incremental rule is anchor == horizon — a
-- lagging anchor means the nightly forecast pass stopped for the code.
-- SCOPE: every index code the pipeline itself forecasts — the SAME
-- admission, read off the bars table here (no stored list): the codes
-- with at least min_closes clean-close rows (the pipeline's
-- OHLC-estimated-row exclusion + its sigma-ladder floor — a younger
-- code is skipped by the pipeline and must not alarm here). 1-day
-- slack for the staggered bar arrival. Mirrors
-- daily_check/strategy/forecast_next_day.sql in the uniform gap-row
-- contract (gap_date / gap_code / detail).
-- Served by server_cluster/maintainer/stage_completeness.py
-- (StageCompletenessReader — the StageGate data phase + GET /stage-
-- completeness).
-- args:
--   min_closes: value int — the sigma ladder's minimum close count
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
SELECT c.latest_date AS gap_date,
       f.code::text AS gap_code,
       'forecast anchor ' || COALESCE(c.latest_date::text, 'never')
         || ' behind bars ' || f.frontier_date::text AS detail
  FROM frontier f
  LEFT JOIN built c ON c.code = f.code
 WHERE c.latest_date IS NULL
    OR c.latest_date < f.frontier_date - INTERVAL '1 day'
