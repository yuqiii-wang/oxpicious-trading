-- Risk CURVES substrate — one security's series of ONE RULE
-- (risk_type + risk_sub_type — the curve grain IS the rule grain,
-- 2026-12-12): the raw level + the own-history trailing rank per
-- date, oldest first.
-- Serves GET /api/analysis/signals/risks/curves
-- args:
--   sec_type:      value smallint — static.label_dim 'sec_type' code
--   codes:         value text[] — the security's STORED code forms
--   risk_type:     value smallint — static.label_dim 'risk_type' code
--   risk_sub_type: value smallint — static.label_dim
--                  'risk_sub_type' code
    SELECT v.date,
           v.value,
           v.pct_rank
    FROM analysis_signals.risk v
    WHERE v.sec_type = {{sec_type}}::smallint
      AND v.code = ANY({{codes}}::text[])
      AND v.risk_type = {{risk_type}}::smallint
      AND v.risk_sub_type = {{risk_sub_type}}::smallint
    ORDER BY v.date
