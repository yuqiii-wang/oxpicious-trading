-- SQL write action — text.news is_big_fluctuation CLEAR (drop flags whose
-- (industry_id, date) no longer survives).
-- Executed by builds/text/big_market_mv.py (BigMarketMv.apply)
--
-- Params (asyncpg $n, in order):
--   $1 industries  TEXT[] — surviving (industry_id, date) pairs, parallel arrays
--   $2 days        DATE[] —
--
-- Only currently-flagged rows are read (ix_news_big_fluctuation, the partial
-- index): the set + clear pair converges exactly like the former single
-- UPDATE over every industry-tagged row. Untagged rows are left untouched,
-- as before.
UPDATE text.news AS n
SET is_big_fluctuation = false
WHERE n.industry_id IS NOT NULL
  AND n.is_big_fluctuation
  AND NOT EXISTS (
      SELECT 1 FROM unnest($1::text[], $2::date[]) AS t(industry_id, d)
      WHERE t.industry_id = n.industry_id AND t.d = n.date)
