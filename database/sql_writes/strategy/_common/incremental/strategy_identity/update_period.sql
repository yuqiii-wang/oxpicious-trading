-- SQL write action — strategy.strategy_identity period update (the
-- incremental extend / in-place rebuild): the live run's OHLC period moves
-- forward to the recomputed run's bar range. start_date / end_date stay
-- the natural business key with strategy_name / sec_type / code, so a
-- twin row on the NEW key (an inactive run over the identical period —
-- only reachable when the horizon moved backward and forward again) is
-- removed first by delete_period_twins.
-- Executed by strategy/_common/incremental.py (TailWriter._update_period
-- — the extend and the in-place rebuild paths).
-- Params (asyncpg $n, in order):
--   $1 seq_id     BIGINT — the live run
--   $2 start_date DATE   — first bar of the recomputed run
--   $3 end_date   DATE   — last bar of the recomputed run
UPDATE strategy.strategy_identity
SET start_date = $2, end_date = $3
WHERE seq_id = $1
