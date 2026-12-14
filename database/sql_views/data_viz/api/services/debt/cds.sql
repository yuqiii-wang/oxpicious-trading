-- CDS index rows (stats.debt_cds — LONG grain) for the Debt page CDS
-- panel: ONE index's full published term structure over time. The WHERE
-- is caller-composed in debt.service.ts (the cds_index code + optional
-- date range as $n fragments — fragments carry no params, the caller
-- passes its own params array). The SELECT list decodes cds_index and
-- bond_tenor through the label index (never CASE). Serves GET /api/debt/cds.
-- args:
--   select_columns: fragment — CDS_SELECT_COLUMNS (debt.service.ts)
--   where_clause: fragment — "WHERE c.cds_index = $1::smallint AND ..." or ""

    SELECT {{select_columns}}
    FROM stats.debt_cds c
    {{where_clause}}
    ORDER BY c.date ASC, c.tenor ASC
