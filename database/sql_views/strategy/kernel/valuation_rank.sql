-- The kernel comb's VALUATION source: one valuation curve
-- (analysis_signals.valuation — the Signals Valuation page's substrate)
-- as its own-history trailing percentile rank, for the run's scope.
-- The kernel reads the rank AT THE BAR (the fetch carries the last
-- published reading forward to the next one, strategy/factors_and_
-- algos/_kernel/fetch.py) and scores CHEAPNESS off it
-- (strategy/factors_and_algos/_kernel/pipeline.py).
-- The primary key (code, sec_type, date, valuation_type) serves the
-- scope: the code set partitions and seeks the index — never a scan.
-- args:
--   sec_type_code: value int — the scope's static.label_dim 'sec_type' code
--   valuation_type: value int — the curve's static.label_dim 'valuation_type' code
--   codes: value text[] — the run's PASSED scope (_common.code_scope.CodeScope), never a stored list
SELECT v.code, v.date, v.pct_rank::float8 AS kernel_val_rank
FROM analysis_signals.valuation v
WHERE v.sec_type = {{sec_type_code}}::smallint
  AND v.valuation_type = {{valuation_type}}::smallint
  AND v.code = ANY({{codes}}::text[])
  -- the warm-up head carries no rank: nothing to score
  AND v.pct_rank IS NOT NULL
