-- SQL write action — analysis_signals.trend_regimes_rules GENERAL row
-- upsert. The trend-regimes pipeline owns the general rule of every
-- (sec_type, trend_regime_type, trend_regime_sub_type) and rewrites it
-- each run (code = '*'); a per-code params row is never touched by this
-- statement (its key differs). Writes the rule document (the rule names
-- its UNDERLYING — the existing store it displays, imported never
-- recomputed — the day states and how the rule is read) and its params:
-- {} (a trend-regime rule adapts nothing).
-- Executed by analysis/analysis_signals/trend_regimes/rules.py
-- (TrendRegimesRulesStep.write)
--
-- Params (asyncpg $n, in order):
--   $1 sec_type             SMALLINT — static.label_dim 'sec_type' code
--   $2 code                 TEXT     — '*' (the general rule)
--   $3 trend_regime_type      SMALLINT — static.label_dim
--                                      'trend_regime_type' code
--   $4 trend_regime_sub_type  SMALLINT — static.label_dim
--                                      'trend_regime_sub_type' code
--   $5 rule_entry           TEXT     — the rule's class name
--   $6 rules                TEXT     — the rule document, JSON (cast ::jsonb)
--   $7 params               TEXT     — the rule's params, JSON (cast ::jsonb)
INSERT INTO analysis_signals.trend_regimes_rules
    (sec_type, code, trend_regime_type, trend_regime_sub_type, rule_entry,
     rules, params, updated_at)
VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7::jsonb, now())
ON CONFLICT (code, sec_type, trend_regime_type, trend_regime_sub_type) DO UPDATE
   SET rule_entry = EXCLUDED.rule_entry,
       rules      = EXCLUDED.rules,
       params     = EXCLUDED.params,
       updated_at = now()
