-- SQL write action — strategy.strategy_risk_factors purge ahead of a
-- recompute (the --force mode and the touched-runs scope:
-- delete-then-upsert, so a factor a recomputed run no longer has never
-- lingers).
-- Executed by strategy/_risks/runner.py (RiskRunner._purge).
-- Params (asyncpg $n, in order): $1 seq_id BIGINT — the run
DELETE FROM strategy.strategy_risk_factors
WHERE seq_id = $1
