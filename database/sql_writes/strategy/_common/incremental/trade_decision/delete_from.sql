-- SQL write action — strategy.trade_decision tail delete (the incremental
-- extend): drop the live run's decisions from the first-divergence date on
-- — the stored last bar's provisional LAST DAY SELL, the bars that arrived
-- since, and anything a source revision changed. The writer re-inserts the
-- recomputed rows in the SAME transaction, decision_no continuing after
-- the kept head, so a crash can never leave the run truncated.
-- ORDER: the run's strategy_risks row and the matching strategy_daily
-- tail are deleted FIRST — their (seq_id, decision_no) FKs are ON DELETE
-- SET NULL and seq_id is NOT NULL, so a decision such a row still
-- references cannot be deleted.
-- Executed by strategy/_common/incremental.py (TailWriter.extend).
-- Params (asyncpg $n, in order):
--   $1 seq_id    BIGINT — the live run
--   $2 from_date DATE    — first date rewritten (inclusive)
DELETE FROM strategy.trade_decision
WHERE seq_id = $1 AND exec_date >= $2
