-- Train Model history — the evaluated kernels of ONE run, in trial
-- order (trial 0 = the first baseline); the UI shows them as one table
-- (grouped by the hierarchical search's stage on staged runs — the
-- stage column + its label_dim decode; NULL = a pre-staged row).
-- Serves GET /api/strategy/singleton/train-info (?run_id pick).
-- args:
--   run_id: value int — the strategy.training_runs run to list trials for
  SELECT run_id, trial_no, kernel, search_metrics, search_loss,
         constraint_ok, no_trades, stage,
         (SELECT d.label FROM static.label_dim d
           WHERE d.domain = 'training_stage'
             AND d.code = t.stage) AS stage_label
  FROM strategy.training_trials t
  WHERE run_id = {{run_id}}
  ORDER BY trial_no
