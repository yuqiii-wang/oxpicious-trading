-- SQL write action — strategy.strategy_identity active flag of ONE run.
-- The incremental runner deactivates a live run (kept, never deleted)
-- whose recompute no longer produces any decision — its signals vanished
-- upstream — so the UI stops showing a run the strategy no longer makes.
-- Executed by strategy/_common/incremental.py (TailWriter.deactivate).
-- Params (asyncpg $n, in order):
--   $1 seq_id    BIGINT  — the run
--   $2 is_active BOOLEAN — the new flag
UPDATE strategy.strategy_identity
SET is_active = $2
WHERE seq_id = $1
