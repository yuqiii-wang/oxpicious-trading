-- SQL write action — analysis_signals.trend_regimes_rules RECONCILE PURGE,
-- the SUB-TYPE grain. The trend-regimes pipeline owns the GENERAL rule
-- rows (code = '*') of every (sec_type, trend_regime_type,
-- trend_regime_sub_type) its rule registry carries; a sub type dropped
-- from a KEPT type (a scope whose underlying holds no rows of it — the
-- industry scope carries no trend rule) must not linger as a
-- current-state rule row. Deletes the general rows of ONE (sec_type,
-- trend_regime_type) whose trend_regime_sub_type is NOT among the carried
-- codes (per-code param rows are never touched — their key differs).
-- Executed by analysis/analysis_signals/trend_regimes/rules.py
-- (TrendRegimesRulesStep._purge_uncarried).
--
-- Params (asyncpg $n, in order):
--   $1 sec_type             SMALLINT — static.label_dim 'sec_type' code
--   $2 trend_regime_type      SMALLINT — the carried trend_regime_type code
--   $3 keep_subs            SMALLINT[] — the carried
--                                      trend_regime_sub_type codes
DELETE FROM analysis_signals.trend_regimes_rules
WHERE code = '*'
  AND sec_type = $1
  AND trend_regime_type = $2
  AND trend_regime_sub_type <> ALL($3::smallint[])
