-- Trending Topics — ONE topic's trending days (text.news_topic_presence
-- at or above a minimum rung) beside the close's POSITION inside its
-- rolling ranges at each of those days: analysis.mov_ave_high_low's
-- range_pos_20d / 60d / 120d / 252d (the 2026-12-14 study B reading —
-- coverage clusters at price extremes, the year-range bottom over all —
-- carried per trending day). The range row follows the underlying's
-- basis: an industry WITH a composite reads the composite's own row
-- (code = industry_id, sec_type industry); a market-state / theme topic
-- the SSE Composite ('000001', sec_type index); an industry WITHOUT a
-- composite (the mapped-index / mapped-ETF fallback) has no range row —
-- its position columns stay NULL. The paths are the service's work: it
-- sets each day on the underlying's close curve (series.sql) — a path
-- value is the curve's close on the offset day over its close on the
-- trending day.
-- Serves GET /api/text/news-topics/implications
-- args:
--   ctes:              fragment — the shared underlying block,
--                      topic-scoped (newsTopicCtes({ topicScope: true }))
--   topic_kind:        value smallint — the 'news_topic_kind' code
--   topic_key:         value text — the topic's flattened identity
--   min_level:         value smallint — the minimum 'news_trend_level'
--                      code the day must have reached
--   kind_industry:     value smallint — the industry 'news_topic_kind'
--                      code
--   kind_market:       value smallint — the market-state code
--   kind_theme:        value smallint — the theme code
--   sec_type_industry: value smallint — the 'sec_type' industry code
--   sec_type_index:    value smallint — the 'sec_type' index code
--   market_code:       value text — the SSE Composite's code
WITH aim AS (
    SELECT {{topic_kind}}::smallint AS topic_kind,
           {{topic_key}}::text      AS topic_key
),
{{ctes}},
-- the analysis.mov_ave_high_low row the topic's range positions read
-- from — UNION ALL arms by basis (no CASE): the composite industry's
-- own row, the market index for the other kinds; a fallback-basis
-- industry matches nothing and its positions come back NULL
pos_tgt AS (
    SELECT a.topic_key AS code, {{sec_type_industry}}::smallint AS sec_type
    FROM aim a
    JOIN has_comp h ON h.industry_id = a.topic_key
    WHERE (SELECT topic_kind FROM aim) = {{kind_industry}}::smallint
    UNION ALL
    SELECT {{market_code}}::text AS code, {{sec_type_index}}::smallint AS sec_type
    WHERE (SELECT topic_kind FROM aim)
            IN ({{kind_market}}::smallint, {{kind_theme}}::smallint)
)
SELECT p.date,
       p.n_articles, p.base_articles, p.z, p.share,
       p.trend_level, p.streak_days, p.n_up_articles, p.n_dn_articles,
       hl.range_pos_20d, hl.range_pos_60d, hl.range_pos_120d, hl.range_pos_252d
FROM text.news_topic_presence p
LEFT JOIN pos_tgt t ON TRUE
LEFT JOIN analysis.mov_ave_high_low hl
       ON hl.code = t.code
      AND hl.sec_type = t.sec_type
      AND hl.date = p.date
WHERE p.topic_kind = {{topic_kind}}::smallint
  AND COALESCE(p.industry_id, p.category_code::TEXT) = {{topic_key}}::text
  AND p.trend_level >= {{min_level}}::smallint
ORDER BY p.date
