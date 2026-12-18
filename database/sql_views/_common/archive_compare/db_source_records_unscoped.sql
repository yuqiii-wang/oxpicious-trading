-- A source TABLE's records for the archive comparison, DATE-ONLY key
-- grain (no scope column to bind) — see db_source_records.sql.
-- args:
--   table: fragment — the source table (schema.table)
--   key_select: fragment — the key columns, comma-separated
--   value_select: fragment — "" or ", col::float8 AS col, ..."
--   date_col: fragment — the date key column
--   date_from: value — date | None inclusive lower bound
--   date_to: value — date | None inclusive upper bound
    SELECT {{key_select}}{{value_select}}
      FROM {{table}}
     WHERE {{date_col}} >= COALESCE({{date_from}}::date, '-infinity'::date)
       AND {{date_col}} <= COALESCE({{date_to}}::date, 'infinity'::date)
