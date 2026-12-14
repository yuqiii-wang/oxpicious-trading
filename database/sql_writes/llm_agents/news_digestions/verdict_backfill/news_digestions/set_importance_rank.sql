-- SQL write action — text.news_digestions policy-IMPORTANCE read (backfill).
-- Executed by llm_agents/news_digestions/verdict_backfill.py
-- (VerdictBackfill.run, executemany, one row per read).
--
-- Writes ONLY the importance pair: the RAW jev score read (importance_score
-- — the expected 0-based level over [普通, 部委级, 中央级], in [0, 2]) and
-- its MAPPED rank (importance_rank — the static.label_dim
-- 'news_importance' code: 0 general / 1 ministry / 2 central, through
-- importance_rank_of's calibrated thresholds 1.0 / 1.5, in Python —
-- never in SQL, per the no-CASE rule).
-- importance_score NULL was the queue marker, so the write also takes the
-- row out of the next run's importance queue. Rows BELOW the official
-- keyword gate never queue (the queue view's EXISTS against
-- static.keyword_maps), so their score stays NULL by design — NULL there
-- means "not a candidate", while this action's write always means "read
-- and answered".
--
-- Params (asyncpg $n, in order):
--   $1 importance_score DOUBLE PRECISION — the jev score read, in [0, 2]
--   $2 importance_rank  SMALLINT — importance_rank_of($1): >= 1.5 → 2,
--                         >= 1.0 → 1, else 0
--   $3 news_id          BIGINT — the digestion row
UPDATE text.news_digestions
   SET importance_score = $1, importance_rank = $2
 WHERE news_id = $3
