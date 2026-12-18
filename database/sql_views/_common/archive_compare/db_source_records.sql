-- A source TABLE's records for the archive comparison — used when a
-- task has no staged csv/md files and its source-of-record is the
-- upstream DB table (the DbSourceAdapter): the key columns plus the
-- declared value columns, scoped to the caller's codes and optional
-- date bounds (COALESCE folds the NULL bound to ±infinity, so one
-- template serves the full-history compare and a bounded one alike;
-- rides the lag-gated SOURCE read connection).
-- args:
--   table: fragment — the source table (schema.table)
--   key_select: fragment — the key columns, comma-separated
--   value_select: fragment — "" or ", col::float8 AS col, ..."
--   date_col: fragment — the date key column
--   scope_col: fragment — the non-date key column the scope binds
--   scope_values: value — the caller's scope values for scope_col
--   date_from: value — date | None inclusive lower bound
--   date_to: value — date | None inclusive upper bound
    SELECT {{key_select}}{{value_select}}
      FROM {{table}}
     WHERE {{scope_col}}::text = ANY({{scope_values}})
       AND {{date_col}} >= COALESCE({{date_from}}::date, '-infinity'::date)
       AND {{date_col}} <= COALESCE({{date_to}}::date, 'infinity'::date)
