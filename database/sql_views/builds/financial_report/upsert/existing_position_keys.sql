-- The position keys already stored for the given sources — the incremental
-- skip set of builds.financial_report (HolderUpsert.existing_position_keys):
-- one row per (code, report_date, list_type, rank), the table's primary key.
-- args:
--   sources: value text[] — the report corpus sources in scope
SELECT code, report_date, list_type, rank
  FROM stats.sec_holder_positions
 WHERE source = ANY({{sources}}::text[])
