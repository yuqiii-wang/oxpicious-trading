-- SQL write action — stats.sec_holder_positions DELETE (--force purge, the
-- whole sources). Executed by builds/financial_report/__main__.py through
-- HolderUpsert.purge_scope when a --force run covers every code of its
-- sources: the position rows of the report corpora in scope are purged
-- and reloaded from the re-parsed reports (a --force run narrowed with
-- --codes takes purge_scope instead, so the other codes' rows survive).
--
-- Params (asyncpg $n, in order):
--   $1 sources  TEXT[] — the report corpus sources purged
DELETE FROM stats.sec_holder_positions
 WHERE source = ANY($1::text[])
