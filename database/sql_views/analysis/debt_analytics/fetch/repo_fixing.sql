-- Debt analytics pipeline (analysis/debt_analytics) — the DR007 fixing
-- per date: FDR007, the 7-day depositary-institution repo fixing
-- (stats.debt_repo_fixing). The funding cost of the carry table
-- (debt_carry).
-- args: none
    SELECT extract(epoch from f.date)::float8 AS date_epoch,
           f.fdr_007::float8                 AS funding_rate
    FROM stats.debt_repo_fixing f
    WHERE f.fdr_007 IS NOT NULL
    ORDER BY f.date
