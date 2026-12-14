-- margins — the K most recent DISTINCT dates across the source
-- tables (the trailing-rewrite window of detect_missing_dates:
-- the newest dates are always re-derived because the margin CSVs
-- land T+1 and repair late, and a build-time hole whose rows exist
-- is never revisited by the missing-date probe).
-- args:
--   source_union: fragment — the UNION ALL of per-table
--       DISTINCT date legs composed in fetch_recent_source_dates
--   k: value int — how many recent dates to return
SELECT DISTINCT date FROM ({{source_union}}) sub
ORDER BY date DESC
LIMIT {{k}}::bigint
