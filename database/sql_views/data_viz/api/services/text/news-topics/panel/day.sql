-- Trending Topics — the DAY LEDGER of one trading day: the corpus's
-- attention volume (articles, distinct keywords and topics, the article
-- count's trailing z) beside the SSE Composite's same-day and next-day
-- return. Always one row — the target date (the requested, else the
-- ledger's latest) with the ledger's latest date beside it; the ledger
-- fields are NULL when the ledger holds no row for the requested date. A
-- zero-article row is an UNCOVERED day (no reading). The index return
-- is read from a 21-day island of bars around the date (the window pass
-- needs the previous and the next bar only).
-- Serves GET /api/text/news-topics/trending
-- args:
--   date: value date — the trading day (NULL = the ledger's latest)
--   index_code: value text — the market index (the pipeline's calendar)
WITH x AS (
    SELECT COALESCE({{date}}::date,
                    (SELECT max(date) FROM text.news_topic_days)) AS date,
           (SELECT max(date) FROM text.news_topic_days)            AS latest_date
),
px AS (
    SELECT b.date, b.close::float8 AS close
    FROM stats.index_basic_stats b
    WHERE b.code = {{index_code}}::text AND b.close IS NOT NULL
      AND b.date BETWEEN (SELECT date FROM x) - 10 AND (SELECT date FROM x) + 10
),
r AS (
    SELECT date,
           close / lag(close) OVER (ORDER BY date) - 1   AS ret,
           lead(close) OVER (ORDER BY date) / close - 1  AS ret_next
    FROM px
)
SELECT x.date, x.latest_date,
       g.n_articles, g.n_keywords, g.n_topics,
       g.base_articles, g.z AS day_z,
       r.ret AS index_ret, r.ret_next AS index_ret_next
FROM x
LEFT JOIN text.news_topic_days g ON g.date = x.date
LEFT JOIN r ON r.date = x.date
