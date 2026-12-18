-- The kernel comb's MARKET-WIDE RISK source: ONE risk curve every code
-- of the run scope reads by date (the first of its kind:
-- risk.margin.exchange_mean — the two exchanges' mean margin financing
-- balance 融资余额, stored at the exchange scope's 'MEAN' code,
-- 2026-12-17). The per-code risk_rank view joins the scope's codes on
-- the substrate's own code; a market-wide curve has no per-code rows —
-- its ONE series is joined to the run scope's codes here (a cross join
-- over the passed codes), so the returned frame keeps the same
-- per-(code, date) shape every other dim returns and the fetch /
-- attach machinery (the per-code staleness forward-fill) is unchanged.
-- The kernel reads the rank AT THE BAR (the fetch carries the last
-- published reading forward to the next one) and scores RISK off it —
-- HIGH rank = the curve's risk end (the market's leveraged end;
-- strategy/factors_and_algos/_kernel/pipeline.py). The PK
-- (code, sec_type, date, risk_type, risk_sub_type) seeks the one
-- storage row per date, then the codes join expands it — never a scan.
-- args:
--   sec_type_code: value int — the STORAGE sec_type's
--                  static.label_dim 'sec_type' code (the exchange
--                  scope, 6 — the mean curve lives there)
--   risk_type:     value int — the curve's static.label_dim 'risk_type' code
--   risk_sub_type: value int — the curve's static.label_dim
--                  'risk_sub_type' code
--   code:          value text — the market-wide STORAGE code ('MEAN')
--   codes:         value text[] — the run's PASSED scope
--                  (_common.code_scope.CodeScope), never a stored list
SELECT x.code, r.date, r.pct_rank::float8 AS kernel_risk_rank
FROM analysis_signals.risk r
JOIN (SELECT unnest({{codes}}::text[]) AS code) x ON TRUE
WHERE r.sec_type = {{sec_type_code}}::smallint
  AND r.code = {{code}}::text
  AND r.risk_type = {{risk_type}}::smallint
  AND r.risk_sub_type = {{risk_sub_type}}::smallint
  -- the warm-up head carries no rank: nothing to score
  AND r.pct_rank IS NOT NULL
