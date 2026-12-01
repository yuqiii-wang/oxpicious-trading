-- SQL write action — strategy.strategy_daily full purge of ONE run (the
-- in-place rebuild). The run keeps its seq_id; its rows are regenerated
-- right after. ORDER: the run's strategy_risks row is purged first, this
-- purge comes before the trade_decision purge — the (seq_id,
-- decision_no) FKs are ON DELETE SET NULL and seq_id is NOT NULL.
-- Executed by strategy/_common/incremental.py (TailWriter.purge).
-- Params (asyncpg $n, in order): $1 seq_id BIGINT — the run rebuilt
DELETE FROM strategy.strategy_daily
WHERE seq_id = $1
