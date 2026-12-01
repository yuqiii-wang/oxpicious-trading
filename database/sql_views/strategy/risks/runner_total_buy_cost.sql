-- Strategy risk runner — each seq's total_buy_cost (peak normalized
-- capital deployed), the stable "% of capital" denominator of the risk
-- score's loss_fraction; every seq of the pass in ONE query.
-- Serves strategy/_risks/runner.py (RiskRunner._bulk_load).
-- args:
--   seq_ids: value bigint[] — the pass's seq ids
SELECT seq_id, total_buy_cost
FROM strategy.strategy_results
WHERE seq_id = ANY({{seq_ids}}::bigint[])
