-- Trending Topics — the EVIDENCE LADDER: what a presence increment of a
-- given size meant for the underlying's same-day move, over the scope
-- asked for (one topic, or a whole kind pooled — NULL topic_key = every
-- topic of the kind; NULL topic_kind = the industry topics pooled).
-- Topic-days are bucketed by z on the trend cuts (width_bucket: 0 = z <
-- 1, 1 = 1..1.5, 2 = 1.5..2, 3 = 2..3, 4 = z >= 3 — the panel's own
-- elevated / burst / strong thresholds) and each bucket reports its
-- days, the mean absolute move, how often the move reached the big-move
-- size, and the mean signed move. The claim the page makes is the
-- table's shape: the move grows with the increment.
-- The block is TOPIC-SCOPED here (the aim CTE): one topic's ladder loads
-- only its own underlying bars; a pooled scope loads its kind's.
-- Serves GET /api/text/news-topics/ladder
-- args:
--   ctes: fragment — the shared underlying block, topic-scoped
--         (newsTopicCtes({ topicScope: true }))
--   topic_kind: value smallint — the 'news_topic_kind' code (NULL = the
--               industry topics pooled)
--   topic_key: value text — one topic's flattened identity (NULL = the
--              whole kind pooled)
--   big_move: value float8 — the "significant move" size (a return, 0.02)
WITH aim AS (
    SELECT {{topic_kind}}::smallint AS topic_kind,
           {{topic_key}}::text      AS topic_key
),
{{ctes}},
x AS (
    SELECT p.z, u.ret
    FROM text.news_topic_presence p
    JOIN und u
      ON u.topic_kind = p.topic_kind
     AND u.topic_key = COALESCE(p.industry_id, p.category_code::TEXT)
     AND u.date = p.date
    WHERE p.z IS NOT NULL AND u.ret IS NOT NULL
      AND ({{topic_kind}}::smallint IS NULL
           OR p.topic_kind = {{topic_kind}}::smallint)
      AND ({{topic_key}}::text IS NULL
           OR COALESCE(p.industry_id, p.category_code::TEXT) = {{topic_key}}::text)
),
b AS (
    SELECT width_bucket(z, ARRAY[1.0, 1.5, 2.0, 3.0]::float8[]) AS bin,
           abs(ret) AS abs_ret, ret
    FROM x
)
SELECT bin,
       count(*)                                   AS n,
       round((avg(abs_ret) * 100)::numeric, 3)    AS mean_abs_ret,
       round((avg((abs_ret >= {{big_move}}::float8)::int) * 100)::numeric, 2) AS p_big,
       round((avg(ret) * 100)::numeric, 3)        AS mean_ret
FROM b
GROUP BY bin
ORDER BY bin
