-- SQL write action — analysis_signals.valuation_rules GENERAL row upsert. The
-- valuation pipeline owns the general rule of every (sec_type,
-- valuation_type, valuation_sub_type) and rewrites it each run
-- (code = '*'); a per-code row — the performance evaluation's params —
-- is never touched by this statement (its key differs). Writes the rule
-- document (the rule names its valuation curve, its two sides and its
-- forward-extremes evaluation) and its params: NO params as a start
-- (2026-12-06, user-directed). The evaluation's dated snapshots are the
-- pipeline's own separate write (analysis_signals.valuation_performance).
-- Executed by analysis/analysis_signals/valuation/rules.py (ValuationRulesStep.write)
--
-- Params (asyncpg $n, in order):
--   $1 sec_type            SMALLINT — static.label_dim 'sec_type' code
--   $2 code                TEXT     — '*' (the general rule)
--   $3 valuation_type      SMALLINT — static.label_dim 'valuation_type' code
--   $4 valuation_sub_type  SMALLINT — static.label_dim 'valuation_sub_type' code
--   $5 rule_entry          TEXT     — the rule's class name
--   $6 rules               TEXT     — the rule document, JSON (cast ::jsonb)
--   $7 params              TEXT     — the rule's params, JSON (cast ::jsonb)
INSERT INTO analysis_signals.valuation_rules
    (sec_type, code, valuation_type, valuation_sub_type, rule_entry,
     rules, params, updated_at)
VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7::jsonb, now())
ON CONFLICT (code, sec_type, valuation_type, valuation_sub_type) DO UPDATE
   SET rule_entry = EXCLUDED.rule_entry,
       rules      = EXCLUDED.rules,
       params     = EXCLUDED.params,
       updated_at = now()
