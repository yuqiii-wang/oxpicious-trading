-- Strategy risk runner — the runs a risk pass resolves: the identity
-- (seq_id, sec_type, code, strategy_name) of the given seq ids. The
-- runner passes exactly the seqs a strategy run touched (extended /
-- rebuilt / new), so risks are recomputed for what changed and never for
-- the superseded inactive history. sec_type rides along because the close
-- prices come from the sec_type's own OHLC table.
-- Serves strategy/_risks/runner.py (RiskRunner.compute_and_upsert_risks).
-- args:
--   seq_ids: value bigint[] — the touched runs' seq ids
SELECT seq_id, sec_type, code, strategy_name
FROM strategy.strategy_identity
WHERE seq_id = ANY({{seq_ids}}::bigint[])
ORDER BY seq_id
