-- SQL write action — strategy.trade_decision evidence refresh (the
-- incremental extend). signal_value / signal_reason are EVIDENCE about a
-- decision — the analysis tier re-stamps them (a cell's bp confidence is
-- anchored to its whole-history mean) without moving a single position.
-- A stored head decision that differs from the recompute ONLY in these two
-- columns is brought up to date here, inside the tail transaction, so the
-- run stays byte-identical to a full rebuild without rewriting the run.
-- Executed by strategy/_common/incremental.py (TailWriter.extend).
-- Params (asyncpg $n, in order):
--   $1 signal_value  NUMERIC — the recomputed auxiliary signal magnitude
--   $2 signal_reason TEXT    — the recomputed reason string
--   $3 seq_id        BIGINT  — the live run
--   $4 decision_no   INTEGER — the stored head decision
UPDATE strategy.trade_decision
SET signal_value = $1, signal_reason = $2
WHERE seq_id = $3 AND decision_no = $4
