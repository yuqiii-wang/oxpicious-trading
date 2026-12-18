-- Market-beta industry curve — ONE industry's composite close series: the
-- stats.industry_basic_stats 'all' pool slice (mean_close = the member
-- indices' mean close rebased to 100 at history start — the composite the
-- repo dates industry moves by). The light read behind the News page's
-- trend card: ONE curve instead of every member index's own series (the
-- chart endpoint). Serves GET /api/analysis/market-beta/industry-curve.
-- args:
--   industry_id: value text — the industry whose composite to plot
SELECT date,
       mean_close::float8 AS mean_close,
       index_count
FROM stats.industry_basic_stats
WHERE industry_id = {{industry_id}}::text
  -- pool_size = 3 is the 'all' slice (static.label_dim 'pool_size');
  -- aggregation_src = 3 the composite row (the per-source margin rows
  -- carry NULL mean_close)
  AND pool_size = 3
  AND aggregation_src = 3
  AND mean_close IS NOT NULL
ORDER BY date ASC
