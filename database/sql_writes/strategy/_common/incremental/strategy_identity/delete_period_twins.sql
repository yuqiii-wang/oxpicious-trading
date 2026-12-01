-- SQL write action — strategy.strategy_identity twin removal ahead of a
-- live run's period update. The natural business key (strategy_name,
-- sec_type, code, start_date, end_date) is UNIQUE, and the incremental
-- runner advances the live run's end_date in place; an INACTIVE run left
-- on the key the live run is moving to (the horizon went backward, then
-- forward again) would violate it. Such a twin is the same strategy over
-- the identical period — the live run supersedes it. The writer logs the
-- count; in normal operation it is always 0.
-- Executed by strategy/_common/incremental.py (TailWriter._update_period).
-- Params (asyncpg $n, in order):
--   $1 seq_id     BIGINT — the live run about to take the key
--   $2 start_date DATE   — its new period start
--   $3 end_date   DATE   — its new period end
DELETE FROM strategy.strategy_identity i
USING strategy.strategy_identity live
WHERE live.seq_id = $1
  AND i.strategy_name = live.strategy_name
  AND i.sec_type = live.sec_type
  AND i.code = live.code
  AND i.start_date = $2
  AND i.end_date = $3
  AND i.seq_id <> live.seq_id
