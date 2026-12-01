-- The TREASURY curve's yield series at ONE standard tenor: the tenor's
-- yield (a cb_<tenor> column of the wide stats.debt_treasury) and its
-- TERM spread over the 1Y yield (the term_spread_<tenor> column; NULL at
-- or below 1Y, which publishes no spread column) — the link for the
-- curve whose classification row carries no credit_curve key. The two
-- column fragments are built by the service from the bond_tenor label,
-- validated against the label index first (never raw user input). Serves
-- GET /api/analysis/debt/yield-curve for the 'cgb' curve.
-- args:
--   code: value text — the curve key (static.debt_classification.code)
--   yield_column: fragment — the tenor's yield column (t.cb_<tenor>)
--   spread_column: fragment — the tenor's term-spread column, or NULL::numeric
    SELECT t.date,
           {{yield_column}} AS yield_pct,
           {{spread_column}} AS spread_pct
    FROM static.debt_classification k
    JOIN stats.debt_treasury t ON k.credit_curve IS NULL
    WHERE k.code = {{code}}::text
    ORDER BY t.date ASC
