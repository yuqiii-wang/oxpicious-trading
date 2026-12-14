-- Macro analytics pipeline (analysis.macro_analytics) — the DR007 fixing
-- per date: FDR007, the 7-day depositary-institution repo fixing
-- (stats.debt_repo_fixing) — the money-market leg of the daily table
-- (macro_market_daily.fdr007_omo7d_gap_bp).
-- args: none
    SELECT extract(epoch from f.date)::float8 AS date_epoch,
           f.fdr_007::float8                 AS fdr_007
    FROM stats.debt_repo_fixing f
    WHERE f.fdr_007 IS NOT NULL
    ORDER BY f.date
