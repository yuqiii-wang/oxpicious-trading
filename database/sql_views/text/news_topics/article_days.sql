-- The article-day probe of the keyword-presence panel: every publish
-- date that carries at least one keyword row of the basis (digested,
-- non-fake, non-blocked origin) from from_date on — rolled to trading
-- days downstream; the set a trading day must exist in to be a target.
-- args:
--   from_date: value date — earliest publish date to probe
SELECT DISTINCT EXTRACT(EPOCH FROM k.date)::float8 AS date_epoch
FROM text.news_keywords k
JOIN text.news n ON n.news_id = k.news_id
JOIN text.news_digestions d ON d.news_id = k.news_id
LEFT JOIN text.news_providers p
       ON p.source = n.source AND p.author = COALESCE(n.author, '')
WHERE k.date >= {{from_date}}::date
  AND COALESCE(d.is_fake_news, false) = false
  AND COALESCE(p.is_blocked, false) = false
