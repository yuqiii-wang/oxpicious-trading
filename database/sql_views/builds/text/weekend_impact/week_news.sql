-- The visible news corpus of ONE weekend grain's window (the 7 days to
-- that grain's Friday) — the weekend impact planner's per-industry and
-- aggregate ask material. Excludes exactly what the News feed excludes
-- by default (the API's defaultExclusionSql in
-- data_viz/api/services/market/news.service.ts): fake-flagged
-- digestions and blocklisted origins — the weekend mode must check the
-- same visible corpus the weekday feed shows.
-- serves: builds.text.weekend_impact.
-- args:
--   window_start: value date — the window's first day (inclusive; the grain's Saturday minus 7)
--   window_end: value date — the window's last day (inclusive; the grain's Friday)
WITH labels AS (
    SELECT DISTINCT ON (industry_id) industry_id, industry_label
    FROM stats.sec_classification
    WHERE industry_label IS NOT NULL
    ORDER BY industry_id, industry_label
)
SELECT n.date,
       n.title,
       n.industry_id,
       l.industry_label,
       n.is_big_fluctuation
FROM text.news n
LEFT JOIN labels l ON l.industry_id = n.industry_id
WHERE n.date BETWEEN {{window_start}}::date AND {{window_end}}::date
  AND NOT EXISTS (SELECT 1 FROM text.news_digestions d
                  WHERE d.news_id = n.news_id AND d.is_fake_news)
  AND NOT EXISTS (SELECT 1 FROM text.news_providers np
                  WHERE np.source = n.source
                    AND np.author = COALESCE(n.author, '')
                    AND np.is_blocked)
ORDER BY n.date DESC
