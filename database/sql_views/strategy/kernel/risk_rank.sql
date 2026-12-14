-- The kernel comb's RISK source: one risk curve
-- (analysis_signals.risk — the Signals Risks page's substrate) as its
-- own-history trailing percentile rank, for the run's scope.
-- The kernel reads the rank AT THE BAR (the fetch carries the last
-- published reading forward to the next one, strategy/factors_and_
-- algos/_kernel/fetch.py) and scores RISK off it — HIGH rank = the
-- curve's risk end (strategy/factors_and_algos/_kernel/pipeline.py).
-- The primary key (code, sec_type, date, risk_type, risk_sub_type)
-- serves the scope: the code set partitions and seeks the index — never
-- a scan.
-- args:
--   sec_type_code: value int — the scope's static.label_dim 'sec_type' code
--   risk_type: value int — the curve's static.label_dim 'risk_type' code
--   risk_sub_type: value int — the curve's static.label_dim 'risk_sub_type' code
--   codes: value text[] — the run's PASSED scope (_common.code_scope.CodeScope), never a stored list
SELECT r.code, r.date, r.pct_rank::float8 AS kernel_risk_rank
FROM analysis_signals.risk r
WHERE r.sec_type = {{sec_type_code}}::smallint
  AND r.risk_type = {{risk_type}}::smallint
  AND r.risk_sub_type = {{risk_sub_type}}::smallint
  AND r.code = ANY({{codes}}::text[])
  -- the warm-up head carries no rank: nothing to score
  AND r.pct_rank IS NOT NULL
