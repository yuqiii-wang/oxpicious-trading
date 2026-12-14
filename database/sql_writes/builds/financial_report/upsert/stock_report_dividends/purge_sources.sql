-- SQL write action — stats.stock_report_dividends DELETE (--force purge,
-- the whole sources). Executed by builds/financial_report/__main__.py
-- through DividendUpsert.purge_scope when a --force run covers every code
-- of its sources (a --codes-narrowed run takes purge_scope instead).
--
-- Params (asyncpg $n, in order):
--   $1 sources  TEXT[] — the dividend sources purged
DELETE FROM stats.stock_report_dividends
 WHERE source = ANY($1::text[])
