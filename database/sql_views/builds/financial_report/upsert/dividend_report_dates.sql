-- The (code, report_date) pairs that already carry dividend facts — the
-- dividend side of builds.financial_report's per-report incremental skip
-- set (a report is re-parsed when EITHER output is missing it). No args.
SELECT DISTINCT code, report_date
  FROM stats.stock_report_dividends
