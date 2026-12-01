-- DB tab — ONE family's write-heavy alert trail: the state-transition
-- rows behind a single db_alerts_top row (the by-top-table aggregate's
-- expansion). The given (schema, table) resolves to its FAMILY ROOT
-- first — its partition parent when it is a live partition child,
-- itself otherwise (a root or a plain table passes through; the liveness
-- never matters) — then every alert row whose rollup root equals it is
-- listed newest first. Membership resolves from the alert table itself
-- through the same one-hop pg_inherits rollup db_alerts_top uses, so
-- the expansion lists exactly the rows the aggregate counted (including
-- dropped partitions' trailing rows — live catalog membership alone
-- would undercount them against the aggregate). Serves GET
-- /api/monitor/db/alerts?schema=&table= (the family-filtered mode).
-- args:
--   schema: value text — the family name to resolve (root or member)
--   table: value text — the family name to resolve (root or member)
--   hours: value int — trailing window in hours (clamped 0-168); 0 = no
--      lower bound — the trail's full retained history (the sampler's
--      --alert-retain-days prunes the table, ~90d)
--   limit: value int — max rows (clamped 1-500)
WITH child AS (
    -- live partition children mapped to their (live, partitioned) parent;
    -- this cluster partitions one level deep, so one hop reaches the root
    SELECT pn.nspname AS parent_schema, pc.relname AS parent_name,
           cn.nspname AS schema, c.relname AS table_name
    FROM pg_inherits i
    JOIN pg_class c  ON c.oid = i.inhrelid
    JOIN pg_namespace cn ON cn.oid = c.relnamespace
    JOIN pg_class pc ON pc.oid = i.inhparent
    JOIN pg_namespace pn ON pn.oid = pc.relnamespace
    JOIN pg_partitioned_table pt ON pt.partrelid = pc.oid
), root AS (
    -- the given name's family root: its partition parent when it is a
    -- live child, itself otherwise (a dropped partition falls through to
    -- itself — its rows still resolve)
    SELECT ch.parent_schema AS schema, ch.parent_name AS name
    FROM child ch
    WHERE (ch.schema, ch.table_name) = ({{schema}}::text, {{table}}::text)
    UNION ALL
    SELECT {{schema}}::text, {{table}}::text
    WHERE NOT EXISTS (
        SELECT 1 FROM child ch
        WHERE (ch.schema, ch.table_name) = ({{schema}}::text, {{table}}::text)
    )
), fam AS (
    -- every alert row rolled up to its family root (the aggregate's
    -- exact mapping — db_alerts_top)
    SELECT COALESCE(ch.parent_schema, a.table_schema) AS top_schema,
           COALESCE(ch.parent_name, a.table_name) AS top_name,
           a.*
    FROM monitor.db_table_alert a
    LEFT JOIN child ch ON ch.schema = a.table_schema AND ch.table_name = a.table_name
)
SELECT f.id, f.raised_at, f.table_schema, f.table_name, f.severity,
       f.write_rate, f.threshold_rate, f.window_s, f.message
FROM fam f
JOIN root r ON r.schema = f.top_schema AND r.name = f.top_name
WHERE ({{hours}}::int <= 0 OR f.raised_at >= now() - make_interval(hours => {{hours}}::int))
ORDER BY f.raised_at DESC, f.id DESC
LIMIT {{limit}}
