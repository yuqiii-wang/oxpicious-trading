-- The run's codes' SIGNALS-TIER HORIZON: the date of each code's latest
-- trend_days row at-or-before the bound. The analysis_signals step
-- writes one trend row for every bar it processed, so this date is
-- exactly the last bar whose family events the tier has recorded for
-- the code — the horizon of the real events + trend the strategy's
-- frame carries. The forecast stamps it on every decision
-- (strategy.forecast_next_day.writer.ModelConfig.inputs_through): a
-- decision made while the tier lags the anchor (an evening UI run
-- between the bar landing and the tier's ~02:00 pass) is re-forecast by
-- the next pass after the tier catches up, though the anchor and the
-- kernel are unchanged. The debt scope never reads this view — its
-- families carry no stored events and no trend split.
-- args:
--   trend_days_table: fragment — the trend-days store
--   sec_type: value smallint — the sec_type's SEC_TYPE_CODE
--   codes: value text[] — the run's codes
--   through: value date — bound the lookup at-or-before this day
SELECT DISTINCT ON (t.code) t.code, t.date
FROM {{trend_days_table}} t
WHERE t.sec_type = {{sec_type}}
  AND t.code = ANY({{codes}})
  AND t.date <= {{through}}
ORDER BY t.code, t.date DESC
