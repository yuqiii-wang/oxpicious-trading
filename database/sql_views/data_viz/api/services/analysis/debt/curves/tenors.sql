-- The standard tenors ONE ChinaBond curve publishes, ascending maturity
-- (bond_tenor code order IS the term structure) — the tenor toggle of a
-- curve's yield chart. A credit curve: the tenors its
-- stats.debt_credit_curve rows carry; the treasury curve (no
-- credit_curve key): the cb_<tenor> columns of stats.debt_treasury, read
-- off the table's own column list. Serves GET /api/analysis/debt/yield-curve/tenors.
-- args:
--   code: value text — the curve key (static.debt_classification.code)
WITH curve AS (
    SELECT k.credit_curve
    FROM static.debt_classification k
    WHERE k.code = {{code}}::text
),
credit AS (
    SELECT DISTINCT c.tenor
    FROM stats.debt_credit_curve c
    JOIN curve k ON k.credit_curve IS NOT NULL AND c.credit_curve = k.credit_curve
),
treasury AS (
    SELECT l.code AS tenor
    FROM static.label_dim l
    JOIN curve k ON k.credit_curve IS NULL
    WHERE l.domain = 'bond_tenor'
      AND EXISTS (
          SELECT 1
          FROM information_schema.columns col
          WHERE col.table_schema = 'stats'
            AND col.table_name = 'debt_treasury'
            AND col.column_name = 'cb_' || l.label)
)
SELECT tenor
FROM (SELECT tenor FROM credit UNION ALL SELECT tenor FROM treasury) t
ORDER BY tenor ASC
