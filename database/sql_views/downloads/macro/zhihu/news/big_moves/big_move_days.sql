-- Big single-day moves of ONE index — the dates downloads.macro.zhihu.news
-- widens with extra queries (cause / reaction / sector / driver / outlook
-- asks on a big-drop / big-rise day). Serves
-- downloads.macro.zhihu.news.big_moves.BigMoveObserver.observe.
-- A day qualifies when the index's daily change_pct (percent) reaches
-- min_abs_pct in EITHER direction.
--
-- Two sources, one row shape (date, change_pct), newest first:
--   * stored daily bars (stats.v_index_daily) over [start_date, end_date];
--   * the RUN day itself: its daily bar is written by the index build,
--     which runs AFTER this crawl's nightly downloads tier, so on the day
--     of a big move the stored bar is still NULL. When end_date's bar is
--     not stored yet, the live stream's last 5-min bar of that day
--     (stats.index_intraday_5min) against the latest stored daily close
--     gives the day's change — the same-night observation. No bar yet
--     (weekend, stream down, before the open) -> no row: the move is
--     observed from the next run instead. The stream's close can differ
--     from the official one by a few tenths of a percent; the next run's
--     stored bar is authoritative and the lookback refresh follows it.
-- args:
--   code        — value text: the observed index (000001 = 上证指数)
--   min_abs_pct — value float8: the |change_pct| floor in percent
--   start_date  — value date: earliest date considered
--   end_date    — value date: latest date considered (the run date)
WITH daily AS (
    SELECT date, change_pct::float8 AS change_pct
    FROM stats.v_index_daily
    WHERE code = {{code}}::text
      AND change_pct IS NOT NULL
      AND date BETWEEN {{start_date}}::date AND {{end_date}}::date
),
prev_close AS (
    SELECT close
    FROM stats.v_index_daily
    WHERE code = {{code}}::text
      AND close IS NOT NULL
      AND date < {{end_date}}::date
    ORDER BY date DESC
    LIMIT 1
),
run_day AS (
    SELECT {{end_date}}::date AS date,
           (SELECT b.close
              FROM stats.index_intraday_5min b
             WHERE b.code = {{code}}::text
               AND b.date = {{end_date}}::date
             ORDER BY b.time DESC
             LIMIT 1) AS close
),
run_day_move AS (
    SELECT run_day.date,
           (run_day.close / prev_close.close - 1.0) * 100.0 AS change_pct
    FROM run_day, prev_close
    WHERE run_day.close IS NOT NULL
      AND NOT EXISTS (SELECT 1 FROM daily WHERE daily.date = run_day.date)
)
SELECT date, change_pct FROM daily WHERE abs(change_pct) >= {{min_abs_pct}}::float8
UNION ALL
SELECT date, change_pct FROM run_day_move WHERE abs(change_pct) >= {{min_abs_pct}}::float8
ORDER BY date DESC
