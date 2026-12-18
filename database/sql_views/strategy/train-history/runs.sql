-- Train Model history — one header row per Train Model click
-- (strategy.training_runs: status + the winner's outcome), newest first.
-- Serves GET /api/strategy/singleton/train-info.
-- n_trials is the REAL count of the run's trial rows (one per
-- evaluated kernel) — the UI labels a run by what actually ran.
-- statics rides too: the study inputs snapshot ("method" picks the UI's
-- strip shape — the hierarchical staged search vs the pre-staged sweep).
-- args:
--   sec_type: value text — 'index' | 'etf' | 'stock' | 'debt'
--   sec_code: value text — the traded security code
--   strategy_name: value text — algo name (binary) or portfolio name (mixed)
  SELECT r.run_id, r.status, r.trials, r.seed, r.test_frac,
         r.started_at, r.finished_at, r.winner_trial_no,
         r.space_size, r.best_params, r.winner_kernel, r.search_metrics,
         r.test_metrics, r.error_text, r.report, r.statics,
         (SELECT count(*) FROM strategy.training_trials t
          WHERE t.run_id = r.run_id) AS n_trials
  FROM strategy.training_runs r
  WHERE r.sec_type = {{sec_type}} AND r.sec_code = {{sec_code}} AND r.strategy_name = {{strategy_name}}
  ORDER BY r.started_at DESC
  LIMIT 10
