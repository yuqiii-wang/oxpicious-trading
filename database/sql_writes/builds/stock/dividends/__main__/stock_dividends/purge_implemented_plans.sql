-- SQL write action — stats.stock_dividends OUTSTANDING-PLAN purge: a plan
-- whose implemented event has landed (same code, per-share equal within a
-- 0.001-yuan tolerance, ex-date on/after the plan's announcement) is that
-- event's pre-implementation face — removed so the truth table never
-- carries both. Executed by builds/stock/dividends/__main__.py
-- (StockDividendsBuild.run, right after the event upsert — the events
-- this run wrote are the purge's read).
--
-- Params: none
DELETE FROM stats.stock_dividends p
 WHERE p.source = 'REPORT'
   AND p.ex_dividend_date IS NULL
   AND p.announcement_date IS NOT NULL
   AND p.dividend_per_share_pre_tax IS NOT NULL
   AND EXISTS (
        SELECT 1
          FROM stats.stock_dividends e
         WHERE e.code = p.code
           AND e.ex_dividend_date IS NOT NULL
           AND e.dividend_per_share_pre_tax IS NOT NULL
           AND abs(e.dividend_per_share_pre_tax
                   - p.dividend_per_share_pre_tax) < 0.001
           AND e.ex_dividend_date >= p.announcement_date)
