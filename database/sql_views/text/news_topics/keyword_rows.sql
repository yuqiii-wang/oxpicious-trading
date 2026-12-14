-- The per-article keyword rows the topic panel aggregates — every
-- extracted keyword of the three audit families (static.keyword_maps
-- category_type 0 industry / 1 market / 2 broadmarket) from from_date on,
-- for the articles of the basis: DIGESTED, non-fake (the text.news_
-- keyword_audit convention) and from a NON-BLOCKED origin. One row per
-- (article, keyword, mapped category): a keyword mapped to several
-- categories yields one row each. Dates ride as epoch float8 (the cudf
-- DB-read convention).
-- args:
--   from_date: value date — earliest publish date to load (a warmup bound)
SELECT k.news_id,
       EXTRACT(EPOCH FROM k.date)::float8           AS date_epoch,
       k.keyword,
       COALESCE(k.count, 0)::int4                   AS n_count,
       m.category_type::int4                        AS category_type,
       m.industry_id,
       m.category_code::int4                        AS category_code
FROM text.news_keywords k
JOIN static.keyword_maps m
  ON m.keyword = k.keyword AND m.category_type IN (0, 1, 2)
JOIN text.news n ON n.news_id = k.news_id
JOIN text.news_digestions d ON d.news_id = k.news_id
LEFT JOIN text.news_providers p
       ON p.source = n.source AND p.author = COALESCE(n.author, '')
WHERE k.date >= {{from_date}}::date
  AND COALESCE(d.is_fake_news, false) = false
  AND COALESCE(p.is_blocked, false) = false
