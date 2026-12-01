-- Debt analytics pipeline (analysis/debt_analytics) — the ChinaBond
-- treasury curve per date, the columns the module's tenor config asks
-- for (cb_<tenor>::float8). Feeds the equity-premium (cb_10y), curve-pca
-- and carry tables (debt_equity_premium, debt_curve_pca, debt_carry).
-- args:
--   select_columns: fragment — the "t.cb_<tenor>::float8 AS cb_<tenor>" list
    SELECT extract(epoch from t.date)::float8 AS date_epoch,
           {{select_columns}}
    FROM stats.debt_treasury t
    ORDER BY t.date
