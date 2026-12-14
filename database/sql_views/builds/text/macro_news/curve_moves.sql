-- One row per (date, tenor) DAILY MOVE of the US treasury curve's four
-- market-watch tenors (stats.us_treasury): the par yield (%) and its
-- day-over-day change in bp (the pct gap × 100 — the debt news build's
-- curve treatment). is_first marks each tenor's first stored day (a
-- level baseline, not a move — the reader drops it).
-- serves: builds.text.macro_news (the big-move detection plan).
-- args: none
SELECT date, 'us_2y'::text AS series, v, dbp, is_first FROM (
    SELECT date, us_2y AS v,
           (us_2y - lag(us_2y) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(us_2y) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.us_treasury WHERE us_2y IS NOT NULL) s
UNION ALL
SELECT date, 'us_5y'::text, v, dbp, is_first FROM (
    SELECT date, us_5y AS v,
           (us_5y - lag(us_5y) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(us_5y) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.us_treasury WHERE us_5y IS NOT NULL) s
UNION ALL
SELECT date, 'us_10y'::text, v, dbp, is_first FROM (
    SELECT date, us_10y AS v,
           (us_10y - lag(us_10y) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(us_10y) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.us_treasury WHERE us_10y IS NOT NULL) s
UNION ALL
SELECT date, 'us_30y'::text, v, dbp, is_first FROM (
    SELECT date, us_30y AS v,
           (us_30y - lag(us_30y) OVER (ORDER BY date)) * 100 AS dbp,
           (lag(us_30y) OVER (ORDER BY date) IS NULL) AS is_first
    FROM stats.us_treasury WHERE us_30y IS NOT NULL) s
ORDER BY date, series
