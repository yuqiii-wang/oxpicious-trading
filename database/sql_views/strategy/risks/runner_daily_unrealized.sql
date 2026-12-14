-- Strategy risk runner — each seq's daily unrealized_pnl series (the
-- exponential risk score's unrealized-loss component and the per-period
-- MTM change both read it), every seq of the pass in ONE query.
-- Serves strategy/_risks/runner.py (RiskInputLoader.load).
-- args:
--   seq_ids: value bigint[] — the pass's seq ids
-- LATERAL-per-seq (2026-12-09 slow-SQL audit item 11): one row per array
-- member drives a per-seq probe of the strategy_daily PK (seq_id,
-- trade_date). The former seq_id = ANY(...) shape flipped the planner to
-- a parallel seq scan of all 32 hash partitions once the bound array
-- carried ~300 ids (measured 13.1s avg vs the 11ms single-seq probe).
-- Array members arrive deduped from the caller — a duplicate member would
-- duplicate that seq's rows.
SELECT s.seq_id, d.trade_date, d.unrealized_pnl
FROM unnest({{seq_ids}}::bigint[]) AS s(seq_id)
CROSS JOIN LATERAL (
    SELECT trade_date, unrealized_pnl
    FROM strategy.strategy_daily
    WHERE seq_id = s.seq_id
    ORDER BY trade_date
) d
ORDER BY s.seq_id, d.trade_date
