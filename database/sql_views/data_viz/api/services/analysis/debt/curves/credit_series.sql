-- ONE CREDIT curve's yield series at ONE standard tenor: the curve's
-- yield to maturity and its CREDIT spread over the same-tenor treasury
-- yield, per session — the link static.debt_classification.credit_curve
-- → stats.debt_credit_curve. Serves GET /api/analysis/debt/yield-curve
-- for the curves that carry a credit_curve key.
-- args:
--   code: value text — the curve key (static.debt_classification.code)
--   tenor: value smallint — the bond_tenor label code
    SELECT c.date,
           c.yield_pct,
           c.spread_pct
    FROM static.debt_classification k
    JOIN stats.debt_credit_curve c ON c.credit_curve = k.credit_curve
    WHERE k.code = {{code}}::text
      AND c.tenor = {{tenor}}::smallint
    ORDER BY c.date ASC
