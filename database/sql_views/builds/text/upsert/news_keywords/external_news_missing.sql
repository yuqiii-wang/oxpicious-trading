-- Non-empty text.news rows stored outside builds.text's direct file loaders
-- that currently have no rows in text.news_keywords: catches newly inserted
-- Q&A / web reference articles and placeholder-to-content upgrades while the
-- '__external__' keyword-taxonomy stamp matches the current vocabulary.
-- args:
--   loader_sources: value text[] — builds.text's direct single-source loaders
SELECT n.news_id, n.title, n.content, n.source, n.date,
       n.industry_id, n.sector_id, n.word_count
FROM text.news n
WHERE (n.source IS NULL OR NOT (n.source = ANY({{loader_sources}}::text[])))
  AND n.content IS NOT NULL
  AND length(trim(n.content)) > 0
  AND NOT EXISTS (
      SELECT 1 FROM text.news_keywords k WHERE k.news_id = n.news_id
  )
ORDER BY n.news_id
