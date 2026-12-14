-- One display label per industry id (the movers' fetch_labels source) —
-- the question text carries the label.
-- serves: builds.text.industry_news.
-- args:
--   industry_ids: value text[] — the picked industries
SELECT DISTINCT ON (industry_id) industry_id, industry_label
FROM stats.sec_classification
WHERE industry_id = ANY({{industry_ids}}::text[])
  AND industry_label IS NOT NULL
ORDER BY industry_id, industry_label
