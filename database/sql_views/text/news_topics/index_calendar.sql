-- The SSE Composite trading calendar — the day grid the keyword-presence
-- panel is built on (weekend / holiday articles roll forward to the next
-- trading day). Same source as text.news_text_daily's calendar.
-- args:
--   index_code: value text — the calendar's index ('000001')
SELECT DISTINCT EXTRACT(EPOCH FROM b.date)::float8 AS date_epoch
FROM stats.v_index_daily b
WHERE b.code = {{index_code}}::text
ORDER BY date_epoch
