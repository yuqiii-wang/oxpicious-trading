-- The run's codes' trend_days classifications since a date (each row
-- (date, trend), ascending) — the trend-aware episode K-absorb's
-- reading (strategy.forecast_next_day.evaluation.RecentBreachScanner):
-- mov_rsi merges a re-entry only when the trend matches the previous
-- breach day's, so the scanner needs the trend each recent breach day
-- sat in (the latest row at-or-before it). The day-context lookup at
-- the anchor stays the trend_state view's.
-- args:
--   trend_days_table: fragment — the trend-days store
--   sec_type: value smallint — the sec_type's SEC_TYPE_CODE
--   codes: value text[] — the run's codes
--   since: value date — rows at-or-after this date
SELECT t.code, t.date, t.trend
FROM {{trend_days_table}} t
WHERE t.sec_type = {{sec_type}}
  AND t.code = ANY({{codes}})
  AND t.date >= {{since}}
ORDER BY t.code, t.date
