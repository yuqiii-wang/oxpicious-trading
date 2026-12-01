-- The debt-type classification's curves as the identity build reads
-- them: each ChinaBond yield curve's key + display name and its LINK to
-- the yield rows (credit_curve — the key its debt_credit_curve rows
-- carry; NULL = the treasury curve, the wide debt_treasury table). The
-- build names debt_identity off this and refuses a curve the
-- classification does not list. Serves builds/bond/curve_identity.py.
-- args: none
    SELECT k.code,
           k.name,
           k.credit_curve
    FROM static.debt_classification k
    ORDER BY k.credit_curve NULLS FIRST
