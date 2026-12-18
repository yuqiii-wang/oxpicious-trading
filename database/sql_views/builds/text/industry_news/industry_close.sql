-- The industry composites' daily mean_close series (pool 'all',
-- aggregation_src 'all' = 3 — the composite row; the per-source margin
-- rows carry NULL mean_close) — the input of the canonical
-- is_big_fluctuation derivation
-- (builds.text.big_market_mv.compute_big_mv_days, imported by the
-- industry news build's planner).
-- serves: builds.text.industry_news.
-- args: none
SELECT industry_id, date, mean_close::float8 AS mean_close
FROM stats.industry_basic_stats
WHERE pool_size = 3 AND aggregation_src = 3
  AND mean_close IS NOT NULL
ORDER BY industry_id, date
