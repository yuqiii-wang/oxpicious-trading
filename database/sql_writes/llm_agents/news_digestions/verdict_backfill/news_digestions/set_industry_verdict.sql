-- SQL write action — text.news_digestions INDUSTRY-relevance verdict (backfill).
-- Executed by llm_agents/news_digestions/verdict_backfill.py
-- (VerdictBackfill.run, executemany, one row per read).
--
-- Writes ONLY the two columns of this verdict: everything the digesting
-- engines produced stays untouched, and so do the other verdicts' reads.
-- p_industry NULL was the queue marker, so the write also takes the row out
-- of the next run's industry queue (a False verdict is a completed read,
-- never re-read).
--
-- Params (asyncpg $n, in order):
--   $1 p_industry  DOUBLE PRECISION — the jev noul read P(行业新闻或行业讨论), in [0, 1]
--   $2 is_industry BOOLEAN — the read at/above the read's gate
--   $3 news_id     BIGINT — the digestion row
UPDATE text.news_digestions
   SET p_industry = $1, is_industry = $2
 WHERE news_id = $3
