-- The report corpus' dividend PLAN facts (kind=plan) — the announced
-- distributions with no ex-date yet; builds/stock/dividends folds them
-- per (code, dividend_year) into the truth table's outstanding-plan rows
-- (see report_implementation.sql for the implementation-fact twin).
-- args:
--   kind: value smallint — static.label_dim 'stock_report_dividend_kind'
--         code for the plan facts (STOCK_REPORT_DIVIDEND_KIND_CODE['plan'])
SELECT code, dividend_year, per_10_cash, total_cash, report_date
  FROM stats.stock_report_dividends
 WHERE kind = {{kind}}::smallint
 ORDER BY code, dividend_year, report_date ASC
