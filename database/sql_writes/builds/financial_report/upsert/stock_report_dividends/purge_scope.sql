-- SQL write action — stats.stock_report_dividends DELETE (--force purge,
-- scoped to codes). Executed by builds/financial_report/__main__.py
-- through DividendUpsert.purge_scope when a --force run was narrowed with
-- --codes: only the discovered reports' codes are purged.
--
-- Params (asyncpg $n, in order):
--   $1 sources  TEXT[] — the dividend sources purged
--   $2 codes    TEXT[] — the codes in scope (DB format, suffix included)
DELETE FROM stats.stock_report_dividends
 WHERE source = ANY($1::text[])
   AND code   = ANY($2::text[])
