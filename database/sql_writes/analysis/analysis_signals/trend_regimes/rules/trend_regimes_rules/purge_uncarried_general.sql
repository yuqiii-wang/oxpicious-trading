-- SQL write action — analysis_signals.trend_regimes_rules RECONCILE PURGE.
-- The trend-regimes pipeline owns the GENERAL rule rows (code = '*') of
-- every (sec_type, trend_regime_type) its rule registry carries; a type
-- dropped from a scope must not linger as a current-state rule row.
-- Deletes the general rows of ONE sec_type whose trend_regime_type is NOT
-- among the carried codes (per-code param rows are never touched — their
-- key differs).
-- Executed by analysis/analysis_signals/trend_regimes/rules.py
-- (TrendRegimesRulesStep._purge_uncarried).
--
-- Params (asyncpg $n, in order):
--   $1 sec_type    SMALLINT — static.label_dim 'sec_type' code
--   $2 keep_types  SMALLINT[] — the carried trend_regime_type codes
DELETE FROM analysis_signals.trend_regimes_rules
WHERE code = '*'
  AND sec_type = $1
  AND trend_regime_type <> ALL($2::smallint[])
