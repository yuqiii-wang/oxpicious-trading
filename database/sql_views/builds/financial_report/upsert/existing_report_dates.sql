-- The (code, report_date) pairs that already carry holder position rows —
-- the per-report incremental skip set of builds.financial_report (a report
-- is re-parsed only when a row of it is missing). No args.
SELECT DISTINCT code, report_date
  FROM stats.sec_holder_positions
