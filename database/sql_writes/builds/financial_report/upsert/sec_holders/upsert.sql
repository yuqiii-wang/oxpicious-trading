-- SQL write action — stats.sec_holders upsert (register the holders a run
-- resolved). Executed by builds/financial_report/__main__.py through
-- HolderUpsert.write_holders (executemany, one row per holder_id). A prior
-- non-NULL type / sub_type never downgrades to NULL: the build resolves a
-- holder's type from ONE row's nature at write time and the closing type
-- pass (HolderReclassifier, reclassify_holders / mirror_holder_type)
-- re-derives it over the holder's WHOLE nature set; the aliases grow by
-- the verbatim variants seen this run (a set union, no duplicates).
-- holder_id is the normalized printed name — see the table's DDL banner
-- (database/sql/stats/sec_holders.sql) for the normalization.
--
-- Params (asyncpg $n, in order):
--   $1 holder_id  TEXT     — the normalized name-as-id
--   $2 name       TEXT     — the canonical display name
--   $3 type       SMALLINT — static.label_dim 'sec_owner_type' code (NULL
--                            until the rule derived it)
--   $4 sub_type   SMALLINT — static.label_dim 'sec_owner_sub_type' code
--   $5 aliases    TEXT[]   — the verbatim name variants seen this run
INSERT INTO stats.sec_holders
    (holder_id, name, type, sub_type, aliases)
VALUES ($1, $2, $3, $4, $5::text[])
ON CONFLICT (holder_id) DO UPDATE SET
    type = COALESCE(stats.sec_holders.type, EXCLUDED.type),
    sub_type = COALESCE(stats.sec_holders.sub_type,
                        EXCLUDED.sub_type),
    aliases = CASE
        WHEN stats.sec_holders.aliases @> EXCLUDED.aliases
        THEN stats.sec_holders.aliases
        ELSE stats.sec_holders.aliases || EXCLUDED.aliases
    END
