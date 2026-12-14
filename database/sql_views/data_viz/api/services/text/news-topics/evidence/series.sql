-- Trending Topics — ONE topic's daily series over the panel's whole
-- span: the presence row of every trading day (articles, baseline, the
-- increment z, the share z, the trend level and streak, the talk
-- direction) beside the underlying's LIVE same-day and next-day return
-- (the shared block's `und`). The page's time slider windows it.
-- The block is TOPIC-SCOPED here (the aim CTE): it loads only this
-- topic's underlying bars, so the whole history costs a few thousand
-- rows.
-- Serves GET /api/text/news-topics/series
-- args:
--   ctes: fragment — the shared underlying block, topic-scoped
--         (newsTopicCtes({ topicScope: true }))
--   topic_kind: value smallint — the 'news_topic_kind' code
--   topic_key: value text — the topic's flattened identity
WITH aim AS (
    SELECT {{topic_kind}}::smallint AS topic_kind,
           {{topic_key}}::text      AS topic_key
),
{{ctes}}
SELECT p.date,
       p.n_articles, p.n_mentions, p.n_keywords, p.share,
       p.base_articles, p.z, p.share_z,
       p.trend_level, p.streak_days, p.n_up_articles, p.n_dn_articles,
       u.ret, u.ret_next,
       u.basis AS underlying_basis
FROM text.news_topic_presence p
LEFT JOIN und u
       ON u.topic_kind = p.topic_kind
      AND u.topic_key = COALESCE(p.industry_id, p.category_code::TEXT)
      AND u.date = p.date
WHERE p.topic_kind = {{topic_kind}}::smallint
  AND COALESCE(p.industry_id, p.category_code::TEXT) = {{topic_key}}::text
ORDER BY p.date
