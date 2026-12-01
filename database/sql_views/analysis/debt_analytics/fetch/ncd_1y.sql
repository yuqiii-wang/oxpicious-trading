-- Debt analytics pipeline (analysis/debt_analytics) — the 1Y ChinaBond
-- NCD (同业存单) yield curves by rating, one row per date. Feeds the
-- NCD-vs-policy-spread table (debt_ncd_policy_spread).
-- args:
--   ncd_aaa: value smallint — 'credit_curve' label code for ncd_aaa
--   ncd_aa_plus: value smallint — 'credit_curve' label code for ncd_aa_plus
--   ncd_aa: value smallint — 'credit_curve' label code for ncd_aa
--   tenor: value smallint — 'bond_tenor' label code for 1y
    SELECT extract(epoch from c.date)::float8 AS date_epoch,
           max(c.yield_pct) FILTER (WHERE c.credit_curve = {{ncd_aaa}})::float8      AS ncd_aaa_1y,
           max(c.yield_pct) FILTER (WHERE c.credit_curve = {{ncd_aa_plus}})::float8 AS ncd_aa_plus_1y,
           max(c.yield_pct) FILTER (WHERE c.credit_curve = {{ncd_aa}})::float8      AS ncd_aa_1y
    FROM stats.debt_credit_curve c
    WHERE c.credit_curve IN ({{ncd_aaa}}, {{ncd_aa_plus}}, {{ncd_aa}})
      AND c.tenor = {{tenor}}
    GROUP BY c.date
    ORDER BY c.date
