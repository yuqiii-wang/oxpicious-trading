-- Debt analytics — ONE series' (curve × tenor) POLICY-BOUND signal rows
-- (analysis.debt_policy_bound, analysis.debt_analytics): the yield, the
-- policy LABEL rate P, the yield−policy spread, the trailing-504 band
-- bounds, the spread rank and the episode-first hysteresis machine
-- (2026-12-13 density study: the top-zone BUY entry graded deep at >=
-- .95, the <= .60 hysteresis SELL exit, the deep-test context marker;
-- the treasury legs fire nothing and carry the band/rank context) — the
-- Short-Term Movs debt panel's Policy Bound type renders THESE rows
-- (2026-12-06 the client-side band/rank/stance evaluator was retired to
-- the pipeline, user-directed "update py logic and sql, ui should do
-- little computation"). The stance / event columns decode through the
-- label_dim 'action' index (0 buy | 1 sell); event_rule through
-- 'debt_pb_rule'.
-- Serves GET /api/analysis/debt/policy-bound
-- args:
--   code: value text — the curve key (static.debt_classification.code)
--   tenor: value smallint — the 'bond_tenor' label code
--   stance_decode: fragment — labelDecodeSql('action', 's.stance')
--   event_decode: fragment — labelDecodeSql('action', 's.event_action')
--   rule_decode: fragment — labelDecodeSql('debt_pb_rule', 's.event_rule')
    SELECT s.date,
           s.yield_pct,
           s.policy_rate,
           s.spread_bp,
           s.band_lower_pct,
           s.band_upper_pct,
           s.spread_rank,
           s.zone_top_peak_rank,
           s.zone_floor_trough_rank,
           {{stance_decode}} AS stance,
           {{event_decode}}  AS event_action,
           {{rule_decode}}   AS event_rule
    FROM analysis.debt_policy_bound s
    WHERE s.curve = {{code}}::text
      AND s.tenor = {{tenor}}::smallint
    ORDER BY s.date ASC
