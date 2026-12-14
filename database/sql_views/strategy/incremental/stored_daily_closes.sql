-- Strategy incremental writer — the STORED daily closes of the runs being
-- extended: the head-verification half the decisions cannot cover. A close
-- restated on a past bar changes that day's strategy_daily row without
-- touching any decision, so the writer compares the stored close series
-- against the recomputed daily rows and rewrites from the first
-- divergence date on.
-- Serves strategy/_common/incremental.py (StoredRunLoader.load).
-- args:
--   seq_ids: value bigint[] — the extended runs' seq ids
-- LATERAL-per-seq (2026-12-09 slow-SQL audit item 11): one row per array
-- member drives a per-seq probe of the strategy_daily PK (seq_id,
-- trade_date). The former seq_id = ANY(...) shape flipped the planner to
-- a parallel seq scan of all 32 hash partitions once the bound array
-- carried ~300 ids (measured 6.0s avg vs the 11ms single-seq probe).
-- Array members arrive deduped from the caller — a duplicate member would
-- duplicate that seq's rows.
SELECT s.seq_id, d.trade_date, d.close_price
FROM unnest({{seq_ids}}::bigint[]) AS s(seq_id)
CROSS JOIN LATERAL (
    SELECT trade_date, close_price
    FROM strategy.strategy_daily
    WHERE seq_id = s.seq_id
    ORDER BY trade_date
) d
ORDER BY s.seq_id, d.trade_date
