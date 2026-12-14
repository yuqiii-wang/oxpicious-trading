-- SQL write action — text.news_digestions market-STIMULUS verdict (backfill).
-- Executed by llm_agents/news_digestions/verdict_backfill.py
-- (VerdictBackfill.run, executemany, one row per read).
--
-- Writes ONLY the two columns of this verdict: everything the digesting
-- engines produced stays untouched, and so do the other verdicts' reads.
-- p_stimulus NULL was the queue marker, so the write also takes the row out
-- of the next run's stimulus queue (a False verdict is a completed read,
-- never re-read).
--
-- Params (asyncpg $n, in order):
--   $1 p_stimulus  DOUBLE PRECISION — the jev noul read P(可能刺激市场的实质性内容), in [0, 1]
--   $2 is_stimulus BOOLEAN — the read at/above the read's gate
--   $3 news_id     BIGINT — the digestion row
UPDATE text.news_digestions
   SET p_stimulus = $1, is_stimulus = $2
 WHERE news_id = $3
