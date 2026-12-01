-- SQL write action — strategy.strategy_daily tail delete (the incremental
-- extend): drop the live run's daily rows from the first-divergence date
-- on. The stored last day always goes — it carried the provisional LAST
-- DAY SELL's after-state — and every later daily row depends on it. The
-- writer re-inserts the recomputed rows in the SAME transaction.
-- ORDER: the run's strategy_risks row is deleted first and its
-- trade_decision tail after — the (seq_id, decision_no) FK is ON DELETE
-- SET NULL and seq_id is NOT NULL, so decisions these rows still
-- reference cannot be deleted.
-- Executed by strategy/_common/incremental.py (TailWriter.extend).
-- Params (asyncpg $n, in order):
--   $1 seq_id    BIGINT — the live run
--   $2 from_date DATE   — first date rewritten (inclusive)
DELETE FROM strategy.strategy_daily
WHERE seq_id = $1 AND trade_date >= $2
