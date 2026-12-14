-- SQL write action — analysis_signals.risk_rules GENERAL row upsert.
-- The risks pipeline owns the general rule of every (sec_type,
-- risk_type, risk_sub_type) and rewrites it each run (code = '*'); a
-- per-code row is never touched by this statement (its key differs).
-- Writes the rule document (naming its risk curve, its two sides and
-- its forward-extremes evaluation) and its params (NO params as a
-- start). The evaluation's dated forecast runs are the pipeline's own
-- separate write (analysis_signals.risk_performance).
-- Executed by analysis/analysis_signals/risks/rules.py (RisksRulesStep.write)
--
-- Params (asyncpg $n, in order):
--   $1 sec_type       SMALLINT — static.label_dim 'sec_type' code
--   $2 code           TEXT     — '*' (the general rule)
--   $3 risk_type      SMALLINT — static.label_dim 'risk_type' code
--   $4 risk_sub_type  SMALLINT — static.label_dim 'risk_sub_type' code
--   $5 rule_entry     TEXT     — the rule's class name
--   $6 rules          TEXT     — the rule document, JSON (cast ::jsonb)
--   $7 params         TEXT     — the rule's params, JSON (cast ::jsonb)
INSERT INTO analysis_signals.risk_rules
    (sec_type, code, risk_type, risk_sub_type, rule_entry,
     rules, params, updated_at)
VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7::jsonb, now())
ON CONFLICT (code, sec_type, risk_type, risk_sub_type) DO UPDATE
   SET rule_entry = EXCLUDED.rule_entry,
       rules      = EXCLUDED.rules,
       params     = EXCLUDED.params,
       updated_at = now()
