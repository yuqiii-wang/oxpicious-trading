-- SQL write action — analysis_signals.signal_compounding_audit purge
-- (one scope). Executed by analysis/signal_rules_audit/compounding.py
-- (CompoundingAuditStep) before the recomputed rows are upserted — the
-- table is CURRENT-STATE per scope (no period grain): every family of
-- the sec_type is rewritten by each run, so rows of a family that no
-- longer carries twins (or cells) must not survive the upsert.
--
-- Params (asyncpg $n, in order):
--   $1 sec_type  SMALLINT — the audit's security scope
DELETE FROM analysis_signals.signal_compounding_audit
WHERE sec_type = $1::smallint
