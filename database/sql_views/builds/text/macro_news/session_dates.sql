-- The macro panel's own session calendar (DISTINCT dates across the
-- three source tables — SGE trading days + US trading days + crypto's
-- every day) — the position scale the macro news build's episode
-- cooldown counts on.
-- serves: builds.text.macro_news.
-- args: none
SELECT DISTINCT date FROM stats.macro_basic_stats
UNION
SELECT DISTINCT date FROM stats.us_index
UNION
SELECT DISTINCT date FROM stats.us_treasury
ORDER BY date
