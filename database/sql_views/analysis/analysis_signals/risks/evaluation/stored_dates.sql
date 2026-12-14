-- Risks EVALUATION — the scope's STORED run dates (own-target
-- bookkeeping read of analysis_signals.risk_performance on the run's
-- WRITE connection): per code the dates it holds forecast run rows at
-- for ONE RULE (risk_type + risk_sub_type).
-- The evaluation step re-measures every month end of the scope on every
-- run and compares against these — a stored date that is no longer a
-- month end of the curve loses its rows, so a curve's run set stays a
-- pure function of its curve.
-- Serves analysis.analysis_signals.risks (RisksEvaluation._drop_stale_dates).
-- args:
--   codes:         value text[] — the run's PASSED scope, the stored
--                  code forms; an EMPTY array = every series
--   sec_type:      value smallint — static.label_dim 'sec_type' code
--   risk_type:     value smallint — static.label_dim 'risk_type' code
--   risk_sub_type: value smallint — static.label_dim 'risk_sub_type'
--                  code
    SELECT p.code,
           extract(epoch FROM p.date)::float8 AS date_epoch
    FROM analysis_signals.risk_performance p
    WHERE p.sec_type = {{sec_type}}::smallint
      AND p.risk_type = {{risk_type}}::smallint
      AND p.risk_sub_type = {{risk_sub_type}}::smallint
      AND (cardinality({{codes}}::text[]) = 0 OR p.code = ANY({{codes}}::text[]))
    GROUP BY p.code, p.date
