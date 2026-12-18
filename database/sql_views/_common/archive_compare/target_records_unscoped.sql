-- The target table's EXISTING records for a DATE-ONLY key grain —
-- same as target_records.sql without the scope-column clause (the
-- comparison's keys carry no second key column to bind).
-- args:
--   table: fragment — the target table (schema.table)
--   key_select: fragment — the key columns, comma-separated
--   value_select: fragment — "" or ", col::float8 AS col, ..."
--   date_col: fragment — the date key column
--   date_candidates: value — date[] the source's dates
    SELECT {{key_select}}{{value_select}}
      FROM {{table}}
     WHERE {{date_col}} = ANY({{date_candidates}}::date[])
