-- US equity index daily bars (stats.us_index — (code, date) LONG grain)
-- for the US Macro page indices panel: the closed three-code set. The
-- WHERE is caller-composed in usmacro.service.ts (optional code + date
-- range as $n fragments — fragments carry no params, the caller passes
-- its own params array). Columns kept in sync with usmacro.service
-- transformIndexRow. Serves GET /api/usmacro/index.
-- args:
--   select_columns: fragment — INDEX_SELECT_COLUMNS (usmacro.service.ts)
--   where_clause: fragment — "WHERE u.code = $1::text AND ..." or ""

    SELECT {{select_columns}}
    FROM stats.us_index u
    {{where_clause}}
    ORDER BY u.date ASC, u.code ASC
