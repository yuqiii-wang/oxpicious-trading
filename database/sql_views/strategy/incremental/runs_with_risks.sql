-- Strategy incremental planner — which of the given runs carry a
-- strategy_risks row. A live run whose period covers its bars counts as
-- up to date ONLY when its risk row exists: the tail rewrite drops the
-- risk row inside its transaction (the strategy_risks → trade_decision FKs
-- are ON DELETE SET NULL over a NOT NULL key half, so it must go before
-- the decisions) and the risk pass refills it right after — a run left
-- without one (a crash between the two) is picked up again instead of
-- being skipped forever.
-- Serves strategy/_common/incremental.py (IncrementalPlanner.plan).
-- args:
--   seq_ids: value bigint[] — the live runs' seq ids
SELECT DISTINCT seq_id
FROM strategy.strategy_risks
WHERE seq_id = ANY({{seq_ids}}::bigint[])
