-- SQL write action — stats.stock_dividends OUTSTANDING-PLAN upsert (the
-- report corpus' announced distributions awaiting implementation; the
-- truth table's ex_dividend_date IS NULL slice, one row per
-- (code, dividend_year) via the partial unique index
-- uq_stock_dividends_outstanding_plan). Executed by
-- builds/stock/dividends/__main__.py (StockDividendsBuild.run,
-- executemany). A plan whose implemented event has landed never reaches
-- this write — the run purges it first (purge_implemented_plans.sql,
-- this directory).
--
-- Params (asyncpg $n, in order):
--   $1 code                       TEXT     — suffixed ticker (002001.SZ)
--   $2 announcement_date          DATE     — the source report's report_date
--   $3 dividend_year              SMALLINT — the distribution's plan year
--   $4 dividend_per_share_pre_tax NUMERIC  — per-10 cash ÷ 10 (yuan/share)
--   $5 total_dividend             NUMERIC  — the plan's total cash in 元
--                                           (2026-12-09 unit consolidation;
--                                           the source total_cash is already
--                                           元, stored direct)
INSERT INTO stats.stock_dividends
    (code, name, announcement_date, record_date, ex_dividend_date,
     dividend_year, dividend_per_share_pre_tax, total_dividend, source)
VALUES ($1, NULL, $2, NULL, NULL, $3, $4, $5, 'REPORT')
ON CONFLICT (code, dividend_year) WHERE ex_dividend_date IS NULL
                                    AND dividend_year IS NOT NULL
DO UPDATE SET
    announcement_date = EXCLUDED.announcement_date,
    dividend_per_share_pre_tax = EXCLUDED.dividend_per_share_pre_tax,
    total_dividend = EXCLUDED.total_dividend,
    last_updated = NOW()
