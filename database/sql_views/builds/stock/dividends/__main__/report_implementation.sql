-- Implemented-dividend facts from the stock financial-report corpus —
-- builds.stock.dividends' FIRST dividend source (per-code fallback: the
-- SSE/SZSE CSVs). Reads what the nightly builds.financial_report parsed
-- out of temps/szse_stock_reports/**.md into stats.stock_report_dividends:
-- one row per (code, dividend_year, seq) 执行情况 fact that carries an
-- ex-dividend date. The whole fact set is small (the report corpus), so
-- no scope slot — the build filters codes host-side.
-- args:
--   kind: value smallint — the implementation code of the label_dim
--     'stock_report_dividend_kind' domain (the caller passes
--     _common.labels.STOCK_REPORT_DIVIDEND_KIND_CODE["implementation"])
SELECT code, ex_date, record_date, per_10_cash, report_date
FROM stats.stock_report_dividends
WHERE kind = {{kind}}::smallint
  AND ex_date IS NOT NULL
ORDER BY code, report_date ASC
