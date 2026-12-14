-- Trending Topics — the topic registry: every topic the keyword-presence
-- panel holds (data-defined: the static.keyword_maps categories with
-- rows in text.news_topic_presence), each with its name, its vocabulary
-- size, its UNDERLYING basis, and its measured mapping quality over the
-- trailing year (the `link` CTE of the shared block). The market-state /
-- theme label is the 'kw_market' / 'kw_theme' label — decoded in the
-- service from the label-code mirror.
-- The block is DATE-SCOPED here (the win CTE): the link figures need
-- only the trailing year of bars, so the bar windows run on a year of
-- rows instead of the whole history.
-- Serves GET /api/text/news-topics/topics
-- args:
--   ctes: fragment — the shared underlying block, date-scoped
--         (newsTopicCtes({ dateScope: true }))
--   scope_days: value int — calendar days of bars loaded behind the
--                ledger's latest day (the link window plus slack)
WITH win AS (
    SELECT (SELECT max(date) FROM text.news_topic_days)      AS at,
           (SELECT max(date) FROM text.news_topic_days)
               - {{scope_days}}::int                          AS since
),
{{ctes}},
topics AS (
    SELECT p.topic_kind,
           COALESCE(p.industry_id, p.category_code::TEXT) AS topic_key,
           max(p.industry_id)   AS industry_id,
           max(p.category_code) AS category_code,
           min(p.date)          AS first_date,
           max(p.date)          AS last_date,
           sum(p.n_articles)    AS articles_total
    FROM text.news_topic_presence p
    GROUP BY 1, 2
),
vocab AS (
    SELECT m.category_type AS topic_kind,
           COALESCE(m.industry_id, m.category_code::TEXT) AS topic_key,
           count(DISTINCT m.keyword) AS n_keywords
    FROM static.keyword_maps m
    WHERE m.category_type IN (0, 1, 2)
    GROUP BY 1, 2
),
basis AS (
    SELECT DISTINCT topic_kind, topic_key, basis
    FROM und
)
SELECT t.topic_kind, t.industry_id, t.category_code,
       l.label        AS industry_label,
       l.sector_label AS sector_label,
       l.is_industry,
       v.n_keywords, t.first_date, t.last_date, t.articles_total,
       b.basis        AS underlying_basis,
       k.link_corr, k.link_n, k.n_bursts, k.burst_abs_ret, k.other_abs_ret
FROM topics t
LEFT JOIN lab l   ON l.industry_id = t.industry_id
LEFT JOIN vocab v ON v.topic_kind = t.topic_kind AND v.topic_key = t.topic_key
LEFT JOIN basis b ON b.topic_kind = t.topic_kind AND b.topic_key = t.topic_key
LEFT JOIN link k  ON k.topic_kind = t.topic_kind AND k.topic_key = t.topic_key
ORDER BY t.topic_kind, l.label NULLS LAST, t.topic_key
