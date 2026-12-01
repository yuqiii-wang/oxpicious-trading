-- Strategy risk runner — each seq's daily unrealized_pnl series (the
-- exponential risk score's unrealized-loss component and the per-period
-- MTM change both read it), every seq of the pass in ONE query.
-- Serves strategy/_risks/runner.py (RiskRunner._bulk_load).
-- args:
--   seq_ids: value bigint[] — the pass's seq ids
SELECT seq_id, trade_date, unrealized_pnl
FROM strategy.strategy_daily
WHERE seq_id = ANY({{seq_ids}}::bigint[])
ORDER BY seq_id, trade_date
