-- Daily data check — analysis_daily step 28
-- (analysis.margins.industry_stocks): the composition-union industry
-- STOCK margin build's frontier (analysis.margin_industry_stock_composition
-- max(date)) vs the stock margin source's frontier
-- (stats.stock_liquidity_margin max(date)) — the same detect_missing_dates
-- source the build itself uses. A lagging row means the nightly
-- composition-margin pass stopped. STRICT (0-day): the build fills from
-- the liquidity dates in the same nightly pass, compared at 07:00 the
-- morning after.
-- Serves margins_industry_stock_composition (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per lagging arm).
-- args: none
SELECT *
FROM (
    SELECT 'composition_stock_margin'::text AS code,
           (SELECT MAX(date) FROM analysis.margin_industry_stock_composition)
               AS latest_date,
           (SELECT MAX(date) FROM stats.stock_liquidity_margin)
               AS frontier_date
) t
WHERE t.latest_date IS NULL OR t.latest_date < t.frontier_date
