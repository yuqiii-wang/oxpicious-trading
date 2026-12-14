-- Trending Topics — ONE trading day's trending topics: the panel rows of
-- the requested date (default: the ledger's latest day) at or above the
-- minimum trend level and inside the requested topic kinds, each joined
-- LIVE to its underlying's same-day return and the NEXT day's, and to
-- its trailing-year mapping quality (the shared block's `und` / `link`).
-- The block is DATE-SCOPED here (the win CTE): the trailing year of
-- bars plus a 10-day island around the viewed date, so a historical day
-- reads its own move at the cost of a year of rows.
-- Serves GET /api/text/news-topics/trending
-- args:
--   ctes: fragment — the shared underlying block, date-scoped
--         (newsTopicCtes({ dateScope: true }))
--   date: value date — the trading day (NULL = the ledger's latest)
--   scope_days: value int — calendar days of bars loaded behind the
--                ledger's latest day (the link window plus slack)
--   kinds: value smallint[] — the 'news_topic_kind' codes to list
--   min_level: value smallint — the minimum 'news_trend_level' code
WITH win AS (
    SELECT COALESCE({{date}}::date,
                    (SELECT max(date) FROM text.news_topic_days)) AS at,
           (SELECT max(date) FROM text.news_topic_days)
               - {{scope_days}}::int                               AS since
),
{{ctes}}
SELECT p.topic_kind, p.industry_id, p.category_code,
       l.label        AS industry_label,
       l.sector_label AS sector_label,
       p.n_articles, p.n_mentions, p.n_keywords, p.share,
       p.base_articles, p.z, p.share_z,
       p.trend_level, p.streak_days, p.n_up_articles, p.n_dn_articles,
       u.ret, u.ret_next,
       u.basis         AS underlying_basis,
       k.link_corr, k.link_n
FROM text.news_topic_presence p
JOIN win w ON w.at = p.date
LEFT JOIN lab l
       ON l.industry_id = p.industry_id
LEFT JOIN und u
       ON u.topic_kind = p.topic_kind
      AND u.topic_key = COALESCE(p.industry_id, p.category_code::TEXT)
      AND u.date = p.date
LEFT JOIN link k
       ON k.topic_kind = p.topic_kind
      AND k.topic_key = COALESCE(p.industry_id, p.category_code::TEXT)
WHERE p.topic_kind = ANY({{kinds}}::smallint[])
  AND p.trend_level >= {{min_level}}::smallint
ORDER BY p.trend_level DESC, p.z DESC NULLS LAST, l.label NULLS LAST,
         p.topic_kind, p.category_code
