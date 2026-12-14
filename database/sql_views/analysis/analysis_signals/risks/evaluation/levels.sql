-- Risks EVALUATION frame — the scope's risk LEVEL rows of ONE RULE
-- (risk_type + risk_sub_type — the curve grain IS the rule grain,
-- 2026-12-12): the forward-extremes evaluation's entries
-- (analysis_signals.risk_performance).
-- Serves analysis.analysis_signals.risks (RisksEvaluation — the
-- evaluation step).
-- args:
--   codes:         value text[] — the run's PASSED scope, the stored
--                  code forms (stock codes keep their exchange suffix);
--                  an EMPTY array = every series (the 'all' universe)
--   sec_type:      value smallint — static.label_dim 'sec_type' code
--   risk_type:     value smallint — static.label_dim 'risk_type' code
--   risk_sub_type: value smallint — static.label_dim 'risk_sub_type'
--                  code
    SELECT r.code,
           extract(epoch FROM r.date)::float8 AS date_epoch,
           r.value::float8,
           r.pct_rank::float8
    FROM analysis_signals.risk r
    WHERE r.sec_type = {{sec_type}}::smallint
      AND r.risk_type = {{risk_type}}::smallint
      AND r.risk_sub_type = {{risk_sub_type}}::smallint
      AND (cardinality({{codes}}::text[]) = 0 OR r.code = ANY({{codes}}::text[]))
