-- Trending Topics — the industry summary of an INDUSTRY topic: its
-- display name and sector (stats.sec_classification) and how many active
-- securities of each kind map to it. Always one row (an aggregate with
-- no grouping): the name and counts are NULL for a keyword industry that
-- has no classified security.
-- Serves GET /api/text/news-topics/underlyings
-- args:
--   industry_id: value text — the topic's industry
SELECT {{industry_id}}::text                            AS industry_id,
       max(industry_label)                              AS label,
       max(sector_label)                                AS sector_label,
       bool_or(is_industry_not_strategy)                AS is_industry,
       count(*) FILTER (WHERE type = 'index' AND is_active) AS n_indices,
       count(*) FILTER (WHERE type = 'etf'   AND is_active) AS n_etfs,
       count(*) FILTER (WHERE type = 'stock' AND is_active) AS n_stocks
FROM stats.sec_classification
WHERE industry_id = {{industry_id}}::text
