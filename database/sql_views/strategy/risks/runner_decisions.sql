-- Strategy risk runner — the decisions of every seq in one pass, fetched
-- in ONE query instead of one per seq (the columns are exactly the
-- per-seq fetch_decisions default + the two columns the price-drawdown
-- and the FT amplified-P&L computations read).
-- Serves strategy/_risks/runner.py (RiskRunner._bulk_load).
-- args:
--   seq_ids: value bigint[] — the pass's seq ids
SELECT seq_id, decision_no, side, exec_date, qty, fill_price,
       position_after, realized_pnl, signal_reason,
       total_qty_before,
       ft_stressed_conf_up, ft_stressed_conf_down
FROM strategy.trade_decision
WHERE seq_id = ANY({{seq_ids}}::bigint[])
ORDER BY seq_id, decision_no
