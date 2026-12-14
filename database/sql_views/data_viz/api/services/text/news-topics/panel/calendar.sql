-- Trending Topics — the DAY CALENDAR of the trending list: which trading
-- days hold topics at or above the minimum trend level inside the requested
-- topic kinds (and, when topic_keys is given, inside that topic set — the
-- nav's L1 pick), with how many topics trended that day and the highest
-- rung any of them reached. The date strip under the panel reads it: one
-- dot per day, typed by the highest rung and sized by the topic count, so
-- the bar reacts to the classification nav exactly like the trending list.
-- topic_keys uses the panel's own flattened identity (industry_id for
-- industry topics, the category code as text for market-state / theme
-- topics — COALESCE, the table's unique-index identity).
-- Serves GET /api/text/news-topics/calendar
-- args:
--   kinds: value smallint[] — the 'news_topic_kind' codes to count
--   min_level: value smallint — the minimum 'news_trend_level' code
--   topic_keys: value text[] — the topics to count (NULL = every topic of
--               the kinds)
SELECT p.date,
       count(*)           AS n_topics,
       max(p.trend_level) AS max_level
FROM text.news_topic_presence p
WHERE p.trend_level >= {{min_level}}::smallint
  AND p.topic_kind = ANY({{kinds}}::smallint[])
  AND ({{topic_keys}}::text[] IS NULL
       OR COALESCE(p.industry_id, p.category_code::TEXT) = ANY({{topic_keys}}::text[]))
GROUP BY p.date
ORDER BY p.date
