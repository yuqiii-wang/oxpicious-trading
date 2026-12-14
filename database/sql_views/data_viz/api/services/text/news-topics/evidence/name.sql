-- Trending Topics — one industry topic's display name (its
-- stats.sec_classification label). The market-state / theme labels are
-- decoded from the label-code mirror in the service.
-- Serves GET /api/text/news-topics/series | /ladder
-- args:
--   industry_id: value text — the topic's industry
SELECT max(industry_label) AS label
FROM stats.sec_classification
WHERE industry_id = {{industry_id}}::text
