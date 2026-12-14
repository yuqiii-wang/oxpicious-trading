-- Per-article frame for the daily news-text sentiment panel: every
-- digested article ABOUT the market from from_date on — the LLM
-- sentiment_level (the jev digestion), non-fake, from a NON-BLOCKED
-- origin — with its provider_type for the source-class split (mapped to
-- the news_source_class code downstream; an origin the registry does not
-- know reads 99 = other). is_market is the RELEVANCE filter: articles
-- not about the market carry no market link (2026-12-12 study).
-- Dates ride as epoch float8 (the cudf DB-read convention).
-- args:
--   from_date: value date — earliest publish date to load (a warmup bound)
SELECT n.news_id,
       EXTRACT(EPOCH FROM n.date)::float8           AS date_epoch,
       d.sentiment_level::float8                    AS sentiment_level,
       COALESCE(p.provider_type, 99)::int4          AS provider_type
FROM text.news n
JOIN text.news_digestions d ON d.news_id = n.news_id
LEFT JOIN text.news_providers p
       ON p.source = n.source AND p.author = COALESCE(n.author, '')
WHERE n.date >= {{from_date}}::date
  AND d.sentiment_level IS NOT NULL
  AND COALESCE(d.is_market, false) = true
  AND COALESCE(d.is_fake_news, false) = false
  AND COALESCE(p.is_blocked, false) = false
