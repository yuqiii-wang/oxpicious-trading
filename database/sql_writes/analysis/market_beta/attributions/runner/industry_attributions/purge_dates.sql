-- SQL write action — analysis.industry_attributions keyed DELETE: the
-- in-place repair's replace side. run_attributions (repair mode) runs it
-- in ONE transaction with the batch's three INSERTs (broad-market,
-- member-index, equal-variant), so every row of the batch's dates is
-- swapped atomically: readers never see a date without rows, and a run
-- killed mid-repair leaves the not-yet-repaired dates detectable again
-- (their NULL rolling rows are still stored) instead of a truncated
-- table.
-- Executed by analysis/market_beta/attributions/runner.py
-- (run_attributions, date-batched write loop)
--
-- Params (asyncpg $n, in order):
--   $1 dates     date[] — the date batch whose rows (every
--                       attribution_type) are replaced
DELETE FROM analysis.industry_attributions
WHERE date = ANY($1::date[])
