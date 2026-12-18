-- SQL write action — strategy.training_trials INSERT (one evaluated model).
-- Executed by strategy.factors_and_algos._oracle.train.persist
-- (insert_trials) as an executemany batch under EVERY per-code run row
-- (the study is cross-code; the Training Logs query runs + trials per
-- code).
--
-- Params (asyncpg $n, in order):
--   $1 run_id        BIGINT — the run header the trials hang under
--   $2 trial_no      INTEGER — 0 = the identity baseline, then the grid
--   $3 kernel        JSONB — the evaluated oracle_model block
--   $4 search_metrics JSONB — the trial's in-sample grade bundle
--   $5 search_loss   DOUBLE PRECISION — the Calmar loss it ranked by
--   $6 constraint_ok BOOLEAN — max drawdown within the 25% cap
--   $7 no_trades     BOOLEAN — the model never traded
--   $8 stage         SMALLINT — 0 baseline / NULL grid (label_dim
--                          training_stage has no code for the exhaustive
--                          sweep)
INSERT INTO strategy.training_trials
    (run_id, trial_no, kernel, search_metrics, search_loss,
     constraint_ok, no_trades, stage)
VALUES ($1, $2, $3::jsonb, $4::jsonb, $5, $6, $7, $8)
ON CONFLICT (run_id, trial_no) DO NOTHING
