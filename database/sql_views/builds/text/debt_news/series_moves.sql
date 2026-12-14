-- One row per (date, series) DAILY MOVE of the debt market's headline
-- stats.v_debt_daily series — the value and its day-over-day change in
-- bp (the pct gap × 100). is_first marks each series' first stored day
-- (a level baseline, not a market move — the reader drops it).
-- serves: builds.text.debt_news (the big-move detection plan).
-- args: none
SELECT date, 'omo_rate'::text AS series, v, dbp, is_first FROM (
    SELECT date, omo_rate AS v,
           (omo_rate - lag(omo_rate) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(omo_rate) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.v_debt_daily WHERE omo_rate IS NOT NULL) s
UNION ALL
SELECT date, 'lpr_1y'::text, v, dbp, is_first FROM (
    SELECT date, lpr_1y AS v,
           (lpr_1y - lag(lpr_1y) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(lpr_1y) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.v_debt_daily WHERE lpr_1y IS NOT NULL) s
UNION ALL
SELECT date, 'lpr_5y'::text, v, dbp, is_first FROM (
    SELECT date, lpr_5y AS v,
           (lpr_5y - lag(lpr_5y) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(lpr_5y) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.v_debt_daily WHERE lpr_5y IS NOT NULL) s
UNION ALL
SELECT date, 'cb_1y'::text, v, dbp, is_first FROM (
    SELECT date, cb_1y AS v,
           (cb_1y - lag(cb_1y) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(cb_1y) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.v_debt_daily WHERE cb_1y IS NOT NULL) s
UNION ALL
SELECT date, 'cb_5y'::text, v, dbp, is_first FROM (
    SELECT date, cb_5y AS v,
           (cb_5y - lag(cb_5y) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(cb_5y) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.v_debt_daily WHERE cb_5y IS NOT NULL) s
UNION ALL
SELECT date, 'cb_10y'::text, v, dbp, is_first FROM (
    SELECT date, cb_10y AS v,
           (cb_10y - lag(cb_10y) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(cb_10y) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.v_debt_daily WHERE cb_10y IS NOT NULL) s
UNION ALL
SELECT date, 'cb_30y'::text, v, dbp, is_first FROM (
    SELECT date, cb_30y AS v,
           (cb_30y - lag(cb_30y) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(cb_30y) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.v_debt_daily WHERE cb_30y IS NOT NULL) s
UNION ALL
SELECT date, 'shibor_o_n'::text, v, dbp, is_first FROM (
    SELECT date, shibor_o_n AS v,
           (shibor_o_n - lag(shibor_o_n) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(shibor_o_n) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.v_debt_daily WHERE shibor_o_n IS NOT NULL) s
UNION ALL
SELECT date, 'shibor_1w'::text, v, dbp, is_first FROM (
    SELECT date, shibor_1w AS v,
           (shibor_1w - lag(shibor_1w) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(shibor_1w) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.v_debt_daily WHERE shibor_1w IS NOT NULL) s
UNION ALL
SELECT date, 'fdr_007'::text, v, dbp, is_first FROM (
    SELECT date, fdr_007 AS v,
           (fdr_007 - lag(fdr_007) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(fdr_007) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.v_debt_daily WHERE fdr_007 IS NOT NULL) s
ORDER BY date, series
