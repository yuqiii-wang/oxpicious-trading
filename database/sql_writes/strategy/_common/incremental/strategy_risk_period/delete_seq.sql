-- SQL write action — strategy.strategy_risk_period purge of ONE run (the
-- in-place rebuild). The risk pass recomputes the run right after.
-- Executed by strategy/_common/incremental.py (TailWriter.purge).
-- Params (asyncpg $n, in order): $1 seq_id BIGINT — the run rebuilt
DELETE FROM strategy.strategy_risk_period
WHERE seq_id = $1
