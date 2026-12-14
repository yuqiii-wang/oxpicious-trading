-- Monthly PBoC statistics rows from stats.v_pboc_monthly (the month-end
-- grain face of stats.pboc_monthly_identity + the five stats.pboc_*
-- satellites: 社会融资规模 increment + stock, official reserve assets, the
-- depository corporations survey — money & credit + the derived M0/M1/M2
-- YoY % + the comparable-caliber M1 appendix — and overseas RMB asset
-- holdings) with the date-range filter pushed down to the database
-- (index-driven WHERE). Columns kept in sync with pboc.service
-- transformPbocRow (PBOC_MONTHLY_FIELDS, shared/types.ts). Serves
-- GET /api/pboc/stats — the Macro page CN region's monthly panels.
-- args:
--   select_columns: fragment — SELECT_COLUMNS (pboc.service.ts)
--   where_clause: fragment — conditional date-range WHERE
--     ("WHERE date >= $1::date AND date <= $2::date") or ""

    SELECT {{select_columns}}
    FROM stats.v_pboc_monthly
    {{where_clause}}
    ORDER BY date ASC
