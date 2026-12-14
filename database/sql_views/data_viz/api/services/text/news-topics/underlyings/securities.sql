-- Trending Topics — the securities an INDUSTRY topic maps to: the
-- stats.sec_classification rows of the industry (its indices and ETFs —
-- the explicit topic -> security mapping; stocks are counted, not
-- listed) with each one's close and same-day return on the requested
-- trading day. Indices read close over prior close (a 30-day window
-- supplies the previous bar); ETFs carry the exchange pct_change.
-- The prior-close divisor is NULLIF-guarded: a malformed zero close
-- (2026-10-19: 000867/000869 carried close=0) reads as a NULL return,
-- never a division-by-zero 500. The window is bounded at the target
-- date — rows after it never reach the output, so computing ret for
-- them only risks dividing by a bad bar the request cannot use.
-- Serves GET /api/text/news-topics/underlyings
-- args:
--   industry_id: value text — the topic's industry
--   date: value date — the trading day (NULL = the ledger's latest day)
WITH sec AS (
    SELECT c.code, c.name, c.type, c.aum
    FROM stats.sec_classification c
    WHERE c.industry_id = {{industry_id}}::text
      AND c.is_active
      AND c.type IN ('index', 'etf')
),
target AS (
    SELECT COALESCE({{date}}::date,
                    (SELECT max(date) FROM text.news_topic_days)) AS date
),
idx AS (
    SELECT s.code, s.name, s.type, s.aum, b.date, b.close,
           b.close / NULLIF(lag(b.close) OVER (PARTITION BY s.code ORDER BY b.date), 0) - 1 AS ret
    FROM sec s
    JOIN stats.index_basic_stats b ON b.code = s.code
    WHERE b.date >= (SELECT date FROM target) - 30
      AND b.date <= (SELECT date FROM target)
      AND b.close IS NOT NULL
),
etf AS (
    SELECT s.code, s.name, s.type, s.aum, b.date, b.close,
           b.pct_change / 100 AS ret
    FROM sec s
    JOIN stats.etf_basic_stats b ON b.code = s.code
    WHERE b.date >= (SELECT date FROM target) - 30
      AND b.date <= (SELECT date FROM target)
      AND b.close IS NOT NULL
),
bars AS (
    SELECT * FROM idx
    UNION ALL
    SELECT * FROM etf
)
SELECT code, name, type, aum, close, ret
FROM bars
WHERE date = (SELECT date FROM target)
ORDER BY (type = 'index') DESC, aum DESC NULLS LAST, code
