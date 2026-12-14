-- SQL write action — analysis_signals.risk_rules RECONCILE PURGE, the
-- SUB-TYPE grain. The risks pipeline owns the GENERAL rule rows
-- (code = '*') of every (sec_type, risk_type, risk_sub_type) its rule
-- registry carries; a sub type dropped from a KEPT type (the
-- roof_floor_gap_risk type's 2026-12-12 same-day revert) must not
-- linger as a current-state rule row. Deletes the general rows of ONE
-- (sec_type, risk_type) whose risk_sub_type is NOT among the carried
-- codes (per-code param rows are never touched — their key differs).
-- Executed by analysis/analysis_signals/risks/rules.py
-- (RisksRulesStep._purge_uncarried).
--
-- Params (asyncpg $n, in order):
--   $1 sec_type    SMALLINT — static.label_dim 'sec_type' code
--   $2 risk_type   SMALLINT — the carried risk_type code
--   $3 keep_subs   SMALLINT[] — the carried risk_sub_type codes
DELETE FROM analysis_signals.risk_rules
WHERE code = '*'
  AND sec_type = $1
  AND risk_type = $2
  AND risk_sub_type <> ALL($3::smallint[])
