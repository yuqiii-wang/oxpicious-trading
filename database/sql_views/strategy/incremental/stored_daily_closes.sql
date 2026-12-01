-- Strategy incremental writer — the STORED daily closes of the runs being
-- extended: the head-verification half the decisions cannot cover. A close
-- restated on a past bar changes that day's strategy_daily row without
-- touching any decision, so the writer compares the stored close series
-- against the recomputed daily rows and rewrites from the first
-- divergence date on.
-- Serves strategy/_common/incremental.py (StoredRunLoader.load).
-- args:
--   seq_ids: value bigint[] — the extended runs' seq ids
SELECT seq_id, trade_date, close_price
FROM strategy.strategy_daily
WHERE seq_id = ANY({{seq_ids}}::bigint[])
ORDER BY seq_id, trade_date
