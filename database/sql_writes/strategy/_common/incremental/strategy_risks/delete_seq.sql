-- SQL write action — strategy.strategy_risks purge of ONE run. Used by
-- the in-place rebuild (--force with an unchanged config, or a period
-- that no longer matches the bars) AND by the incremental tail rewrite:
-- the nine pnl_*_decision_no / confidence_*_decision_no FKs to
-- trade_decision are ON DELETE SET NULL over a key half (seq_id) that is
-- NOT NULL, so a decision the risk row references cannot be deleted —
-- this row always goes first. The risk pass recomputes the run right
-- after.
-- Executed by strategy/_common/incremental.py (TailWriter.extend / purge).
-- Params (asyncpg $n, in order): $1 seq_id BIGINT — the run
DELETE FROM strategy.strategy_risks
WHERE seq_id = $1
