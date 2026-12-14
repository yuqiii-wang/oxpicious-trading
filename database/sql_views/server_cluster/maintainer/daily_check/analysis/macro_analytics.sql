-- Daily data check — analysis_daily (analysis.macro_analytics): each of
-- the four tables' latest date vs its OWN source frontier — the module's
-- fetch templates' sources.
--   overnight_passthrough  vs EVERY index code's latest close date (the
--                      pipeline's scope is its passed --codes argument,
--                      the full index universe by default — no stored
--                      list here; over the whole universe the latest
--                      close date carries a real-open bar)
--   market_regime        vs stats.debt_treasury (the ChinaBond curve
--                      dates are the regime's period dates; read on
--                      end_date — the current half-year's frontier)
--   market_daily         vs stats.debt_treasury (its row grain)
--   policy_events        vs the latest 7D OMO rate step on record (the
--                      event series through its documented end
--                      2026-10-30 — analysis.macro_analytics.config
--                      .OMO_7D_SERIES_END; an event table, so its
--                      frontier is the last step itself, not a session)
-- A lagging row means the nightly macro-analytics pass stopped writing.
-- STRICT (0-day): the pass runs in the same nightly chain, compared at
-- 07:00 the morning after.
-- Serves analysis.macro_analytics (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per lagging table).
-- args: none
SELECT *
FROM (
    SELECT 'overnight_passthrough'::text AS code,
           (SELECT MAX(date) FROM analysis.macro_overnight_passthrough) AS latest_date,
           (SELECT MAX(date) FROM stats.index_basic_stats WHERE close IS NOT NULL)
               AS frontier_date
    UNION ALL
    SELECT 'market_regime',
           (SELECT MAX(end_date) FROM analysis.macro_market_regime),
           (SELECT MAX(date) FROM stats.debt_treasury WHERE cb_10y IS NOT NULL)
    UNION ALL
    SELECT 'market_daily',
           (SELECT MAX(date) FROM analysis.macro_market_daily),
           (SELECT MAX(date) FROM stats.debt_treasury WHERE cb_10y IS NOT NULL)
    UNION ALL
    SELECT 'policy_events',
           (SELECT MAX(date) FROM analysis.macro_policy_events),
           (SELECT MAX(q.date)
              FROM (SELECT o.date,
                           o.omo_rate,
                           lag(o.omo_rate) OVER (ORDER BY o.date) AS prev_rate
                      FROM stats.debt_omo o
                     WHERE o.omo_rate IS NOT NULL
                       AND (o.omo_tenor_label = '7D'
                            OR (coalesce(o.omo_tenor_label, '') = '' AND o.omo_rate_1d IS NULL))
                       AND o.date <= DATE '2026-10-30') q
             WHERE q.prev_rate IS NOT NULL
               AND q.omo_rate <> q.prev_rate)
) t
WHERE t.latest_date IS NULL OR t.latest_date < t.frontier_date
