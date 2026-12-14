-- Valuation EVALUATION frame — the scope's valuation LEVEL rows of one
-- valuation type: the forward-extremes evaluation's entries
-- (analysis_signals.valuation_performance).
--
-- THE TARGET IS THE CURVE ITSELF (2026-12-06, user-directed "just
-- evaluate the curve highs/lows even if it is based on benchmark offset,
-- rather than src underlying movement curves"): the forward high / low
-- are measured on the rule's own curve — the PE level (a no-benchmark
-- curve) on equity, the spread level (a benchmark-offset curve: credit
-- yield minus treasury, yield minus the policy rate) on debt — so the
-- level column IS the target and no price join applies. The two modes
-- (with / without a benchmark) differ only in how the curve was built;
-- the evaluation reads them alike.
--
-- Serves analysis.analysis_signals.valuation (ValuationEvaluation — the evaluation step).
-- args:
--   codes:            value text[] — the run's PASSED scope, the stored
--                      code forms (stock codes keep their exchange
--                      suffix; a debt series is '<curve>_<tenor>'); an
--                      EMPTY array = every series (the 'all' universe)
--   sec_type:         value smallint — static.label_dim 'sec_type' code
--   valuation_type:   value smallint — static.label_dim
--                      'valuation_type' code
    SELECT v.code,
           extract(epoch FROM v.date)::float8 AS date_epoch,
           v.value::float8,
           v.pct_rank::float8
    FROM analysis_signals.valuation v
    WHERE v.sec_type = {{sec_type}}::smallint
      AND v.valuation_type = {{valuation_type}}::smallint
      AND (cardinality({{codes}}::text[]) = 0 OR v.code = ANY({{codes}}::text[]))
