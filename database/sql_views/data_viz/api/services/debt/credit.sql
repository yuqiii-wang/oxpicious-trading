-- Credit-curve rows (stats.debt_credit_curve — LONG grain) for the Debt
-- page credit panels: ONE curve family's rating curves at ONE tenor. The
-- WHERE is caller-composed in debt.service.ts (curve codes + optional
-- tenor + date range as $n fragments — fragments carry no params, the
-- caller passes its own params array). The SELECT list decodes
-- credit_curve through the label index (never CASE). Serves
-- GET /api/debt/credit.
-- args:
--   select_columns: fragment — CREDIT_SELECT_COLUMNS (debt.service.ts)
--   where_clause: fragment — "WHERE c.credit_curve = ANY($1::smallint[]) AND ..." or ""

    SELECT {{select_columns}}
    FROM stats.debt_credit_curve c
    {{where_clause}}
    ORDER BY c.date ASC, c.credit_curve ASC
