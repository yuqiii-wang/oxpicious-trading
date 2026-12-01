-- ONE curve's debt-type classification row: its name, risk class, curve
-- family and its LINK to the yield rows (credit_curve — the key its
-- debt_credit_curve rows carry; NULL = the treasury curve, whose rows
-- are the wide debt_treasury table). The yield-curve endpoints
-- dispatch on that key. Serves GET /api/analysis/debt/yield-curve*.
-- args:
--   code: value text — the curve key (static.debt_classification.code)
    SELECT k.code,
           k.name,
           k.sector_id,
           k.sector_label,
           k.industry_id,
           k.industry_label,
           k.credit_curve
    FROM static.debt_classification k
    WHERE k.code = {{code}}::text
