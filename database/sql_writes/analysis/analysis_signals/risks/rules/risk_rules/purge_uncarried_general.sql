-- SQL write action — analysis_signals.risk_rules RECONCILE PURGE.
-- The risks pipeline owns the GENERAL rule rows (code = '*') of every
-- (sec_type, risk_type) its rule registry carries; a type dropped from
-- a scope must not linger as a current-state rule row. Deletes the
-- general rows of ONE sec_type whose risk_type is NOT among the
-- carried codes (per-code param rows are never touched — their key
-- differs; the pipeline writes none today anyway).
-- Executed by analysis/analysis_signals/risks/rules.py
-- (RisksRulesStep._purge_uncarried).
--
-- Params (asyncpg $n, in order):
--   $1 sec_type    SMALLINT — static.label_dim 'sec_type' code
--   $2 keep_types  SMALLINT[] — the carried risk_type codes
DELETE FROM analysis_signals.risk_rules
WHERE code = '*'
  AND sec_type = $1
  AND risk_type <> ALL($2::smallint[])
