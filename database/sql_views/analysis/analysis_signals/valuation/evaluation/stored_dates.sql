-- Valuation EVALUATION — the scope's STORED snapshot dates (own-target
-- bookkeeping read of analysis_signals.valuation_performance on the run's WRITE
-- connection): per code the dates it holds snapshot rows at. The
-- evaluation step re-measures every month end of the scope on every run
-- and compares against these — a stored date that is no longer a month
-- end of the curve (a late source row backfilled a month-end hole and
-- moved the month end) loses its rows, so a curve's snapshot set stays a
-- pure function of its curve.
-- Serves analysis.analysis_signals.valuation (ValuationEvaluation._drop_stale_dates).
-- args:
--   codes:            value text[] — the run's PASSED scope, the stored
--                      code forms; an EMPTY array = every series
--   sec_type:         value smallint — static.label_dim 'sec_type' code
--   valuation_type:   value smallint — static.label_dim
--                      'valuation_type' code
    SELECT p.code,
           extract(epoch FROM p.date)::float8 AS date_epoch
    FROM analysis_signals.valuation_performance p
    WHERE p.sec_type = {{sec_type}}::smallint
      AND p.valuation_type = {{valuation_type}}::smallint
      AND (cardinality({{codes}}::text[]) = 0 OR p.code = ANY({{codes}}::text[]))
    GROUP BY p.code, p.date
