-- Daily data check — analysis_daily step 2 (analysis.mov_ave_spread):
-- analysis.mov_ave_spreads_detail max(date) per sec_type vs that
-- sec_type's identity frontier (stats.{etf,index,stock,industry}_identity
-- and — for the macro scope, sec_type 5 — stats.v_macro_series_identity,
-- the same identity view the pipeline's own incremental diff uses). A
-- lagging sec_type means the nightly detail+rsi pass stopped for it.
-- The money_flow internal step's table (analysis.mov_ave_money_flow —
-- one row per source row since 2026-12-07, the value source of the
-- analysis_signals money-flow families vwap / mfi / cmf / ad) rides the
-- SAME per-sec_type frontier test under its own row key
-- ('money_flow:<sec_type>') — it moves in lockstep with the detail
-- table (the TableStep family's shared target dates), so a lag here
-- means the step stopped while the detail pass went on.
-- The high_low internal step's table (analysis.mov_ave_high_low — the
-- rolling 20 / 60 / 120 / 252-day highs / lows, one row per source row
-- since 2026-12-14) rides the same test under 'high_low:<sec_type>'.
-- STRICT (0-day): the detail builds from the identity dates in the same
-- nightly pass, compared at 07:00 the morning after.
-- Serves analysis.mov_ave_spread (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per lagging sec_type and table).
-- args: none
WITH frontier AS (
    SELECT 0 AS sec_type, 'etf'::text AS sec_label,
           MAX(date) AS frontier_date
    FROM stats.etf_identity
    UNION ALL
    SELECT 1, 'index', MAX(date) FROM stats.index_identity
    UNION ALL
    SELECT 2, 'stock', MAX(date) FROM stats.stock_identity
    UNION ALL
    SELECT 3, 'industry', MAX(date) FROM stats.industry_identity
    UNION ALL
    SELECT 5, 'macro', MAX(date) FROM stats.v_macro_series_identity
),
detail_built AS (
    SELECT sec_type, MAX(date) AS latest_date
    FROM analysis.mov_ave_spreads_detail
    GROUP BY sec_type
),
money_flow_built AS (
    SELECT sec_type, MAX(date) AS latest_date
    FROM analysis.mov_ave_money_flow
    GROUP BY sec_type
),
high_low_built AS (
    SELECT sec_type, MAX(date) AS latest_date
    FROM analysis.mov_ave_high_low
    GROUP BY sec_type
)
SELECT f.sec_label AS code, b.latest_date, f.frontier_date
FROM frontier f
LEFT JOIN detail_built b ON b.sec_type = f.sec_type
WHERE b.latest_date IS NULL OR b.latest_date < f.frontier_date
UNION ALL
SELECT 'money_flow:' || f.sec_label AS code, m.latest_date,
       f.frontier_date
FROM frontier f
LEFT JOIN money_flow_built m ON m.sec_type = f.sec_type
WHERE m.latest_date IS NULL OR m.latest_date < f.frontier_date
UNION ALL
SELECT 'high_low:' || f.sec_label AS code, h.latest_date,
       f.frontier_date
FROM frontier f
LEFT JOIN high_low_built h ON h.sec_type = f.sec_type
WHERE h.latest_date IS NULL OR h.latest_date < f.frontier_date
