-- Macro analytics pipeline (analysis.macro_analytics) — the reverse-repo
-- outstanding balance per date (stats.debt_repo.repo_cumulative, in yuan
-- since the 2026-12-09 unit consolidation): the PBoC liquidity-stance
-- gauge of the daily table (macro_market_daily.repo_outstanding).
-- args: none
    SELECT extract(epoch from r.date)::float8 AS date_epoch,
           r.repo_cumulative::float8         AS repo_cumulative
    FROM stats.debt_repo r
    ORDER BY r.date
