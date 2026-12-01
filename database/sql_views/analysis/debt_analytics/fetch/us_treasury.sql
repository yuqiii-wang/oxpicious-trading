-- Debt analytics pipeline (analysis.debt_analytics) — the US Treasury
-- daily par yields at the matched tenors (stats.us_treasury, the
-- stats.us_macro_identity US banking-day calendar). The UST leg of the
-- CN-US spread table (debt_cn_us_spread).
-- args: none
    SELECT extract(epoch from u.date)::float8 AS date_epoch,
           u.us_2y::float8  AS us_2y,
           u.us_5y::float8  AS us_5y,
           u.us_10y::float8 AS us_10y,
           u.us_30y::float8 AS us_30y
    FROM stats.us_treasury u
    WHERE u.us_2y IS NOT NULL AND u.us_5y IS NOT NULL
      AND u.us_10y IS NOT NULL AND u.us_30y IS NOT NULL
    ORDER BY u.date
