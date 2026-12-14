-- The interbank market's own session calendar (DISTINCT dates) — the
-- position scale the debt news build's episode cooldown counts on.
-- serves: builds.text.debt_news.
-- args: none
SELECT DISTINCT date
FROM stats.debt_calendar
ORDER BY date
