-- SQL write action — strategy.algo_configs upsert of a TRAINED oracle model.
-- Executed by strategy/factors_and_algos/_oracle/train/persist.py
-- (upsert_trained_model).
--
-- Params (asyncpg $n, in order):
--   $1 sec_type       TEXT — the scope's sec_type
--   $2 sec_code       TEXT — the code the model was trained on
--   $3 strategy_name  TEXT — 'oracle' (the ft-less config name the binary
--                           run loads its params under)
--   $4 start_date     DATE — the training date
--   $5 end_date       DATE — 9999-12-31
--   $6 params         JSONB — the model payload: the oracle_model block +
--                           min_holding_period (pinned 1) + params_version
INSERT INTO strategy.algo_configs
    (sec_type, sec_code, strategy_name, start_date, end_date, params,
     is_default)
VALUES ($1, $2, $3, $4, $5, $6::jsonb, FALSE)
ON CONFLICT (sec_type, sec_code, strategy_name, start_date, end_date)
DO UPDATE SET params = EXCLUDED.params,
              is_default = FALSE,
              updated_at = now()
