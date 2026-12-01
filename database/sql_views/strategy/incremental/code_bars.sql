-- Strategy incremental planner — each code's replayable bar range: the
-- first / last bar date in the sec_type's OHLC table, capped at the
-- analysis horizon (the runner trims its frame to the same cap). A code
-- with no bar at or before the horizon is absent — nothing to run. The
-- incremental verdict compares this range with the live run's period.
-- Serves strategy/_common/incremental.py (IncrementalPlanner.plan).
-- args:
--   bars_table: fragment — the sec_type's SEC_TYPE_BASIC_STATS_TABLE
--   codes: value text[] — the run's codes
--   horizon: value date — the analysis horizon cap (NULL = uncapped)
SELECT b.code, MIN(b.date) AS first_date, MAX(b.date) AS last_date
FROM {{bars_table}} b
WHERE b.code = ANY({{codes}}::text[])
  AND ({{horizon}}::date IS NULL OR b.date <= {{horizon}}::date)
GROUP BY b.code
