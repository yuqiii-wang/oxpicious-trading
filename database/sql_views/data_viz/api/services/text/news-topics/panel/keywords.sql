-- Trending Topics — ONE topic's KEYWORD MAPPING: every keyword of the
-- topic's vocabulary (the static.keyword_maps rows naming it — the
-- explicit keyword -> topic map) with the day's counts where the word
-- fired, and EVERY other category the same keyword maps to (a keyword
-- may feed several topics: its mention counts for each).
-- Serves GET /api/text/news-topics/keywords
-- args:
--   ctes: fragment — the shared underlying block (newsTopicCtes; this
--         view reads its lab CTE only)
--   date: value date — the trading day (NULL = no day counts, the
--         vocabulary alone)
--   topic_kind: value smallint — the 'news_topic_kind' code
--   topic_key: value text — the topic's flattened identity
--     (industry_id for kind 0, the category code as text for kinds 1-2)
WITH {{ctes}},
topic_kw AS (
    SELECT m.keyword
    FROM static.keyword_maps m
    WHERE m.category_type = {{topic_kind}}::smallint
      AND COALESCE(m.industry_id, m.category_code::TEXT) = {{topic_key}}::text
),
fired AS (
    SELECT k.keyword, k.n_articles, k.n_mentions, k.base_articles, k.z
    FROM text.news_topic_keywords k
    WHERE k.date = {{date}}::date
      AND k.topic_kind = {{topic_kind}}::smallint
      AND COALESCE(k.industry_id, k.category_code::TEXT) = {{topic_key}}::text
),
maps AS (
    SELECT m.keyword,
           m.category_type AS topic_kind,
           m.industry_id,
           m.category_code,
           l.label          AS industry_label
    FROM static.keyword_maps m
    LEFT JOIN lab l ON l.industry_id = m.industry_id
    WHERE m.category_type IN (0, 1, 2)
      AND m.keyword IN (SELECT keyword FROM topic_kw)
)
SELECT t.keyword,
       f.n_articles, f.n_mentions, f.base_articles, f.z,
       mp.topic_kind     AS map_kind,
       mp.industry_id    AS map_industry_id,
       mp.category_code  AS map_category_code,
       mp.industry_label AS map_industry_label
FROM topic_kw t
LEFT JOIN fired f  ON f.keyword = t.keyword
LEFT JOIN maps  mp ON mp.keyword = t.keyword
ORDER BY f.n_articles DESC NULLS LAST, f.z DESC NULLS LAST, t.keyword,
         mp.topic_kind, mp.industry_id, mp.category_code
