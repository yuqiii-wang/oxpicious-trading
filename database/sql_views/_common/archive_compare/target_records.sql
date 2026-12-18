-- The target table's EXISTING records under the archive comparison's
-- bound scope (_common.archive_compare.ArchiveComparison.run): the key
-- columns plus — for the FULL comparison — the declared value columns,
-- read ONLY on the dates the source holds and the scope codes it
-- carries (the candidate sets the caller already holds — never a
-- whole-table scan; runs on the task's OWN-TARGET write connection).
-- args:
--   table: fragment — the target table (schema.table)
--   key_select: fragment — the key columns, comma-separated
--   value_select: fragment — "" or ", col::float8 AS col, ..."
--   date_col: fragment — the date key column
--   date_candidates: value — date[] the source's dates
--   scope_col: fragment — the non-date key column the scope binds
--   scope_values: value — the source's own values for scope_col
    SELECT {{key_select}}{{value_select}}
      FROM {{table}}
     WHERE {{date_col}} = ANY({{date_candidates}}::date[])
       AND {{scope_col}}::text = ANY({{scope_values}})
