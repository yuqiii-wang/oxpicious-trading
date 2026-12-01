-- SQL write action — strategy.trade_decision full purge of ONE run (the
-- in-place rebuild: --force with an unchanged config, or a period that no
-- longer matches the bars). The run keeps its seq_id; its rows are
-- regenerated right after. ORDER: the run's strategy_risks row and its
-- strategy_daily purge run FIRST — their (seq_id, decision_no) FKs are
-- ON DELETE SET NULL and seq_id is NOT NULL, so a decision such a row
-- still references cannot be deleted.
-- Executed by strategy/_common/incremental.py (TailWriter.purge).
-- Params (asyncpg $n, in order): $1 seq_id BIGINT — the run rebuilt
DELETE FROM strategy.trade_decision
WHERE seq_id = $1
