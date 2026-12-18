-- SQL write action — strategy.training_runs INSERT (start a run header).
-- Executed by strategy/factors_and_algos/_oracle/train/persist.py
-- (start_run) BEFORE the study, so a crashed run stays visible.
--
-- Params (asyncpg $n, in order):
--   $1 sec_type       TEXT — the scope's sec_type
--   $2 sec_code       TEXT — the code of this header row
--   $3 strategy_name  TEXT — 'oracle'
--   $4 trials         INTEGER — the grid's size
--   $5 seed           INTEGER — NULL (an exhaustive grid has no shuffle)
--   $6 test_frac      REAL — the gate span's fraction
--   $7 statics        JSONB — the study inputs (method 'exhaustive', the
--                           axes, the execution statics)
--   $8 gpu_mode       TEXT — the cudf.pandas mode the study ran in
INSERT INTO strategy.training_runs
    (sec_type, sec_code, strategy_name, trials, seed, test_frac,
     statics, gpu_mode, status)
VALUES ($1, $2, $3, $4, $5, $6, $7::jsonb, $8, 'running')
RETURNING run_id
