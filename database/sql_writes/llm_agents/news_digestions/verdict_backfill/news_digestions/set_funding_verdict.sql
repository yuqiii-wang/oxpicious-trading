-- SQL write action — text.news_digestions FUNDING-inflow verdict (backfill).
-- Executed by llm_agents/news_digestions/verdict_backfill.py
-- (VerdictBackfill.run, executemany, one row per read).
--
-- Writes ONLY the two columns of this verdict: everything the digesting
-- engines produced stays untouched, and so do the other verdicts' reads.
-- p_funding NULL was the queue marker, so the write also takes the row out
-- of the next run's funding queue (a False verdict is a completed read,
-- never re-read). Rows BELOW the funding keyword gate never queue (the
-- queue view's EXISTS against static.keyword_maps), so their p_funding
-- stays NULL by design — NULL there means "not a candidate", while this
-- action's write always means "read and answered".
--
-- Params (asyncpg $n, in order):
--   $1 p_funding  DOUBLE PRECISION — the jev noul read P(明确表明有新增资金将要流入), in [0, 1]
--   $2 is_funding BOOLEAN — the read at/above the read's gate
--   $3 news_id    BIGINT — the digestion row
UPDATE text.news_digestions
   SET p_funding = $1, is_funding = $2
 WHERE news_id = $3
