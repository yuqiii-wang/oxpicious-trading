-- Trending Topics — the topic registry's companion read: the panel's
-- date span (the page's latest trading day and first day) and the day
-- ROSTER of the covered days (the ledger holds every trading day from
-- the first article day; a zero-article row is an UNCOVERED day with no
-- reading) — the page's latest covered day (the day the list reads
-- until the user pins one). Ascending text dates, so the client reads
-- the last element as the latest covered day.
-- Serves GET /api/text/news-topics/topics
-- args: none
SELECT min(date) AS first_date,
       max(date) AS last_date,
       max(date) FILTER (WHERE n_articles > 0) AS last_covered_date,
       count(*)  AS n_days,
       array_agg(date::text ORDER BY date)
           FILTER (WHERE n_articles > 0)      AS covered_days
FROM text.news_topic_days
