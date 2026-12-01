-- Debt analytics pipeline (analysis/debt_analytics) — the MLF tender
-- days with their operation rate (stats.debt_mlf.mlf_rate): the
-- observations of the MLF policy-rate step in the
-- NCD-vs-policy-spread table (debt_ncd_policy_spread).
-- args: none
    SELECT extract(epoch from m.date)::float8 AS date_epoch,
           m.mlf_rate::float8                AS mlf_rate
    FROM stats.debt_mlf m
    WHERE m.mlf_rate IS NOT NULL
    ORDER BY m.date
