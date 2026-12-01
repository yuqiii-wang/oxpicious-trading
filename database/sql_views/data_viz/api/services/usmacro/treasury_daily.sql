-- Daily US macro rows from stats.v_us_treasury_daily (us_macro_identity +
-- us_treasury join: one row per US business day with the par yield curve
-- and the market-standard term spreads) with the date-range filter pushed
-- down to the database (index-driven WHERE). Columns kept in sync with
-- usmacro.service transformTreasuryRow. Serves GET /api/usmacro.
-- args:
--   select_columns: fragment — SELECT_COLUMNS column list (usmacro.service.ts)
--   where_clause: fragment — conditional date-range WHERE
--     ("WHERE date >= $1::date AND date <= $2::date") or ""

    SELECT {{select_columns}}
    FROM stats.v_us_treasury_daily
    {{where_clause}}
    ORDER BY date ASC
