-- One row per (date, series) DAILY MOVE of the watched macro panel —
-- the 8 global instruments (stats.macro_basic_stats) + the 4 US
-- headline indexes (stats.us_index): the close and its stored day-over-
-- day change in % (change_pct = close vs the previous close, computed
-- by builds.macro / builds.us_macro). is_first marks each series' first
-- stored day (a level baseline, not a move — the reader drops it).
-- serves: builds.text.macro_news (the big-move detection plan).
-- args: none
SELECT date, 'Au99.99'::text AS series, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.macro_basic_stats WHERE code = 'Au99.99') s
UNION ALL
SELECT date, 'Ag99.99'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.macro_basic_stats WHERE code = 'Ag99.99') s
UNION ALL
SELECT date, 'GC'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.macro_basic_stats WHERE code = 'GC') s
UNION ALL
SELECT date, 'SI'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.macro_basic_stats WHERE code = 'SI') s
UNION ALL
SELECT date, 'NG'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.macro_basic_stats WHERE code = 'NG') s
UNION ALL
SELECT date, 'CL'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.macro_basic_stats WHERE code = 'CL') s
UNION ALL
SELECT date, 'BTC'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.macro_basic_stats WHERE code = 'BTC') s
UNION ALL
SELECT date, 'ETH'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.macro_basic_stats WHERE code = 'ETH') s
UNION ALL
SELECT date, 'SPX'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.us_index WHERE code = 'SPX') s
UNION ALL
SELECT date, 'IXIC'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.us_index WHERE code = 'IXIC') s
UNION ALL
SELECT date, 'DJI'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.us_index WHERE code = 'DJI') s
UNION ALL
SELECT date, 'DXY'::text, v, dpct, is_first FROM (
    SELECT date, close AS v, change_pct AS dpct,
           (change_pct IS NULL) AS is_first
    FROM stats.us_index WHERE code = 'DXY') s
ORDER BY date, series
