-- options vol-index stats pipeline — the (underlying_code, date)
-- candidate set: every stored options_vol_index row (the stats table is one
-- row per vol-index row). Rendered by _missing_code_date_pairs against the
-- stats table's own PKs.
-- args:
--   sec_filter: fragment — the venue filter (empty, or
--       "AND t.underlying_target_type = '<TYPE>'" from
--       _sec_type_where)

        SELECT DISTINCT v.underlying_code,
               extract(epoch from v.date)::float8 AS date
        FROM analysis.options_vol_index v
        WHERE EXISTS (
            SELECT 1
            FROM stats.options_terms t
            WHERE t.underlying_code = v.underlying_code
              {{sec_filter}}
        )
        ORDER BY v.underlying_code, date
