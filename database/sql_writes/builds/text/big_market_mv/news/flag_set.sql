-- SQL write action — text.news is_big_fluctuation SET (flag the surviving
-- big-move days).
-- Executed by builds/text/big_market_mv.py (BigMarketMv.apply)
--
-- Params (asyncpg $n, in order):
--   $1 industries  TEXT[] — surviving (industry_id, date) pairs, parallel arrays
--   $2 days        DATE[] — (compute_big_mv_days: |chg| >= 3% at an RSI(3)
--                  rail, 5-trading-day cooldown)
--
-- Only industry-tagged rows that are NOT flagged yet are touched — the
-- former single UPDATE restamped every industry-tagged row on every run
-- (26.8k rows to maintain a 75-row flag set, 2026-11-27). Untagged rows
-- never carry the flag (the clear action leaves them alone too).
UPDATE text.news AS n
SET is_big_fluctuation = true
WHERE n.industry_id IS NOT NULL
  AND NOT n.is_big_fluctuation
  AND EXISTS (
      SELECT 1 FROM unnest($1::text[], $2::date[]) AS t(industry_id, d)
      WHERE t.industry_id = n.industry_id AND t.d = n.date)
