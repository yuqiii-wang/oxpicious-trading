-- Dividend events for ONE stock code (accepts both suffixed and bare forms
-- via code variants — bare 6-digit codes would otherwise fall back to a
-- REGEXP_REPLACE full scan; idx_stock_dividends_code_exdate stays usable).
-- Dated EVENTS only (ex_dividend_date IS NOT NULL) — the chart's markPoints
-- need real dates; the outstanding plans (NULL ex-date) are not events.
-- Serves GET /api/stock/daily (also the composition pie's per-stock OHLC
-- expansion).
-- args:
--   codes: value text[] — codeVariants(code)
  SELECT code, ex_dividend_date, record_date,
         dividend_per_share_pre_tax, dividend_per_share_post_tax,
         total_dividend, pre_close_price, open_price
    FROM stats.stock_dividends
 WHERE code = ANY({{codes}}::text[])
   AND ex_dividend_date IS NOT NULL
 ORDER BY ex_dividend_date ASC
