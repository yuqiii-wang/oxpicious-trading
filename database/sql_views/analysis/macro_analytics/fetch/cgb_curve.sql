-- Macro analytics pipeline (analysis.macro_analytics) — the ChinaBond
-- treasury curve 10Y / 30Y yields per date (stats.debt_treasury): the
-- row grain of the daily table (macro_market_daily) and the bond leg of
-- the policy events (macro_policy_events).
-- args: none
    SELECT extract(epoch from t.date)::float8 AS date_epoch,
           t.cb_10y::float8 AS cb_10y,
           t.cb_30y::float8 AS cb_30y
    FROM stats.debt_treasury t
    WHERE t.cb_10y IS NOT NULL
    ORDER BY t.date
