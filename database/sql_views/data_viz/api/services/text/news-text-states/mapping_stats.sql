-- News Text States mapping stats — how well ONE source class's daily
-- news mood tracks its index, over the whole stored history and on the
-- days whose sample is big enough to trust: the Pearson correlation of
-- the level with the SAME-DAY return (what the panel measures) and with
-- the NEXT day's (what it does not — the page says so), on two bases:
-- 'all' = every day with a reading, 'reliable' = the days with at least
-- reliable_min scored articles (the 2026-12-12 study: same-day r is 0.02
-- on 1-3 scored articles and ~0.45 from 8).
-- Serves GET /api/text/news-text-states/mapping-stats
-- args (each binds once):
--   scope_kind: value int — the produced scope kind ('news_scope_kind' 0)
--   scope_code: value text — the scope's index code ('000001')
--   source_class: value int — the requested 'news_source_class' code
--   reliable_min: value int — the scored-article floor of the 'reliable' basis
WITH s AS (
    SELECT b.date,
           b.close / lag(b.close) OVER (ORDER BY b.date) - 1 AS ret,
           lead(b.close) OVER (ORDER BY b.date) / b.close - 1 AS next_ret,
           m.n_scored, m.sent_level
    FROM stats.index_basic_stats b
    LEFT JOIN text.news_text_daily m
      ON m.date = b.date
     AND m.scope_kind = {{scope_kind}}::smallint
     AND m.source_class = {{source_class}}::smallint
    WHERE b.code = {{scope_code}}::text
      AND b.close IS NOT NULL
)
SELECT 'all' AS basis,
       count(*)             AS n_days,
       corr(sent_level, ret)      AS same_day_r,
       corr(sent_level, next_ret) AS next_day_r
FROM s
WHERE sent_level IS NOT NULL
UNION ALL
SELECT 'reliable',
       count(*),
       corr(sent_level, ret),
       corr(sent_level, next_ret)
FROM s
WHERE sent_level IS NOT NULL
  AND n_scored >= {{reliable_min}}::int
