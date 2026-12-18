-- SQL write action — strategy.training_runs UPDATE (finish a run header).
-- Executed by strategy/factors_and_algos/_oracle/train/persist.py
-- (finish_run): flips the header to 'completed' / 'failed' with the
-- study's outcome.
--
-- Params (asyncpg $n, in order):
--   $1  run_id           BIGINT — the header row
--   $2  status           TEXT — 'completed' | 'failed'
--   $3  error_text       TEXT — NULL on completion
--   $4  winner_trial_no  INTEGER — the winning trial's number
--   $5  space_size       NUMERIC — the grid's size
--   $6  best_params      JSONB — the winner's algo_configs payload
--   $7  winner_kernel    JSONB — the winner's oracle_model block
--   $8  search_metrics   JSONB — the winner's in-sample grade bundle
--   $9  test_metrics     JSONB — the winner's test grade bundle
--   $10 report           JSONB — {gate, full_series, grid}
--   $11 log_text         TEXT — the captured study log
UPDATE strategy.training_runs
   SET status = $2,
       finished_at = now(),
       error_text = $3,
       winner_trial_no = $4,
       space_size = $5,
       best_params = $6::jsonb,
       winner_kernel = $7::jsonb,
       search_metrics = $8::jsonb,
       test_metrics = $9::jsonb,
       report = $10::jsonb,
       log_text = $11
 WHERE run_id = $1
