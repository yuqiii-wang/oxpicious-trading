-- SQL write action — stats.sec_holder_positions DELETE (--force purge,
-- scoped to codes). Executed by builds/financial_report/__main__.py
-- through HolderUpsert.purge_scope when a --force run was narrowed with
-- --codes: only the discovered reports' codes are purged — a --codes
-- --force probe must not wipe the other codes' rows of the same source.
--
-- Params (asyncpg $n, in order):
--   $1 sources  TEXT[] — the report corpus sources purged
--   $2 codes    TEXT[] — the codes in scope (DB format, suffix included)
DELETE FROM stats.sec_holder_positions
 WHERE source = ANY($1::text[])
   AND code   = ANY($2::text[])
