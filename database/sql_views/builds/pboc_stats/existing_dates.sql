-- The PBoC monthly statistics build's own-target bookkeeping read: every
-- date each family table already holds — the incremental planner diffs
-- them against the source month-ends per table (PK filter; the identity
-- is the family's calendar, never the proof a leaf is loaded). One row
-- per (table_key, date); table_key is the stats table name without the
-- schema. Serves builds.pboc_stats.pipeline (existing_dates).
-- args: none
SELECT 'pboc_monthly_identity' AS table_key, date FROM stats.pboc_monthly_identity
UNION ALL
SELECT 'pboc_afre_flow', date FROM stats.pboc_afre_flow
UNION ALL
SELECT 'pboc_afre_stock', date FROM stats.pboc_afre_stock
UNION ALL
SELECT 'pboc_depository_corp_survey', date FROM stats.pboc_depository_corp_survey
UNION ALL
SELECT 'pboc_official_reserve', date FROM stats.pboc_official_reserve
UNION ALL
SELECT 'pboc_overseas_rmb_assets', date FROM stats.pboc_overseas_rmb_assets
