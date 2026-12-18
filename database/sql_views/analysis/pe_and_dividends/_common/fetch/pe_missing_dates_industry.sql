-- pe stage per-key missing-date probe — INDUSTRY leg
-- (analysis.pe_and_dividends).
--
-- Same contract as pe_missing_dates_stock (the per-key complement of
-- date-grain detection — see that file's banner), over the composite
-- source slice: stats.industry_basic_stats pool-'all' (pool_size = 3),
-- mean_close non-null, mean_pe strictly positive. The active-universe
-- filter rides the stats.industry_identity reshape view (code =
-- industry_id).
-- args:
--   cutoff: value date — active-universe window start (the SAME
--           recent-trading-day cutoff fetch_active_codes uses)
SELECT b.date,
       count(*) AS n_missing
FROM stats.industry_basic_stats b
WHERE b.pool_size = 3
  AND b.aggregation_src = 3
  AND b.mean_close IS NOT NULL
  AND b.mean_pe > 0
  AND b.industry_id IN (
      SELECT i.code FROM stats.industry_identity i WHERE i.date >= {{cutoff}})
  AND NOT EXISTS (
      SELECT 1
      FROM analysis.pe p
      WHERE p.code = b.industry_id
        AND p.sec_type = 3
        AND p.date = b.date)
GROUP BY b.date
ORDER BY b.date
