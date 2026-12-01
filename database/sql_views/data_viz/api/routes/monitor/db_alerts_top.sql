-- DB tab — the write-heavy alert trail AGGREGATED TO THE TOP TABLE: one
-- row per family root, every alert row (monitor.db_table_alert is written
-- PER TABLE — per partition when a partitioned family trips) rolled up to
-- its partitioned parent via the same one-hop pg_inherits mapping the
-- workload panel uses (db_tables_latest.sql's child CTE); names no longer
-- in the catalog (dropped partitions' trailing rows) roll to themselves.
-- Serves GET /api/monitor/db/alerts/top.
-- args:
--   hours: value int — trailing window in hours (clamped 0-168); 0 = no
--      lower bound — the trail's full retained history (the sampler's
--      --alert-retain-days prunes the table, ~90d)
--   limit: value int — max rows after ordering (clamped 1-500)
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
), top AS (
    SELECT COALESCE(ch.parent_schema, a.table_schema) AS top_schema,
           COALESCE(ch.parent_name, a.table_name) AS top_name,
           a.table_schema AS src_schema, a.table_name AS src_name,
           a.severity, a.write_rate, a.threshold_rate, a.raised_at
    FROM monitor.db_table_alert a
    LEFT JOIN child ch ON ch.schema = a.table_schema AND ch.table_name = a.table_name
    WHERE ({{hours}}::int <= 0 OR a.raised_at >= now() - make_interval(hours => {{hours}}::int))
)
SELECT top_schema, top_name,
       count(*) AS alert_count,
       count(DISTINCT (src_schema, src_name)) AS table_count,
       max(severity) AS max_severity,
       max(write_rate) AS peak_write_rate,
       max(threshold_rate) AS peak_threshold_rate,
       max(raised_at) AS last_raised_at
FROM top
GROUP BY top_schema, top_name
ORDER BY max_severity DESC, last_raised_at DESC, top_schema, top_name
LIMIT {{limit}}
