-- Daily US overnight-rate rows from stats.v_us_short_rate_daily
-- (us_macro_identity + us_short_rate join: one row per US business day
-- with SOFR + percentiles + USD-bn volume, the IORB administered rate,
-- and the derived SOFR−IORB spread) with the date-range filter pushed
-- down to the database (index-driven WHERE). Columns kept in sync with
-- usmacro.service transformShortRateRow. Serves GET /api/usmacro/rates.
-- args:
--   select_columns: fragment — SHORT_RATE_SELECT_COLUMNS (usmacro.service.ts)
--   where_clause: fragment — conditional date-range WHERE
--     ("WHERE date >= $1::date AND date <= $2::date") or ""

    SELECT {{select_columns}}
    FROM stats.v_us_short_rate_daily
    {{where_clause}}
    ORDER BY date ASC
