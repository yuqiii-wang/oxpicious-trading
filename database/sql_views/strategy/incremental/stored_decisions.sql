-- Strategy incremental writer — the STORED decisions of the runs being
-- extended (every DECISION_COLUMNS column, in decision_no order): the
-- writer compares the stored head against the recomputed run and rewrites
-- from the first divergence date on.
-- Serves strategy/_common/incremental.py (StoredRunLoader.load).
-- args:
--   seq_ids: value bigint[] — the extended runs' seq ids
SELECT seq_id, decision_no, side, exec_date,
       qty, fill_price, normalized_fill_price, normalized_mean_buy_price,
       position_before, position_after, cash_before, cash_after,
       total_qty_before, total_qty_after,
       realized_pnl, slippage, fee,
       signal_value, signal_reason,
       ft_stressed_conf_up, ft_stressed_conf_down
FROM strategy.trade_decision
WHERE seq_id = ANY({{seq_ids}}::bigint[])
ORDER BY seq_id, decision_no
