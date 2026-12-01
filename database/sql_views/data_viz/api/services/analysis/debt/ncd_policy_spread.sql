-- Debt analytics — the NCD-vs-policy-rate funding gauge per trading
-- day: the 1Y NCD yields by rating, the carried-forward MLF and 7D OMO
-- policy rates (steps; NULL where unknown), and the six spreads
-- (percentage points). The UI slices via dataZoom — the whole history
-- is served.
-- Serves GET /api/analysis/debt/ncd-policy-spread
-- args: none
    SELECT s.date,
           s.ncd_aaa_1y,
           s.ncd_aa_plus_1y,
           s.ncd_aa_1y,
           s.mlf_rate,
           s.omo_rate_7d,
           s.ncd_spread_mlf_aaa,
           s.ncd_spread_mlf_aa_plus,
           s.ncd_spread_mlf_aa,
           s.ncd_spread_omo_aaa,
           s.ncd_spread_omo_aa_plus,
           s.ncd_spread_omo_aa
    FROM analysis.debt_ncd_policy_spread s
    ORDER BY s.date ASC
