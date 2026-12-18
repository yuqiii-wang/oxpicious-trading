-- All non-empty text.news rows stored outside builds.text's direct file
-- loaders (Q&A / online_search_summary reference hits and ai_daily web refs):
-- used when the '__external__' keyword-taxonomy stamp is absent or stale (or
-- under --force) to re-derive and rewrite their text.news_keywords rows.
-- args:
--   loader_sources: value text[] — builds.text's direct single-source loaders
SELECT n.news_id, n.title, n.content, n.source, n.date,
       n.industry_id, n.sector_id, n.word_count
FROM text.news n
WHERE (n.source IS NULL OR NOT (n.source = ANY({{loader_sources}}::text[])))
  AND n.content IS NOT NULL
  AND length(trim(n.content)) > 0
ORDER BY n.news_id
