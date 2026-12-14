-- SQL write action — analysis_signals.signal_side_balance purge (one
-- scope). Executed by analysis/signal_rules_audit/balance.py
-- (SideBalanceStep) before the recomputed ladder is upserted — the
-- table is CURRENT-STATE per scope: every series / step / side of the
-- sec_type is rewritten by each --balance run, so rows of a series the
-- sweep no longer carries must not survive the upsert.
--
-- Params (asyncpg $n, in order):
--   $1 sec_type  SMALLINT — the audit's security scope
DELETE FROM analysis_signals.signal_side_balance
WHERE sec_type = $1::smallint
