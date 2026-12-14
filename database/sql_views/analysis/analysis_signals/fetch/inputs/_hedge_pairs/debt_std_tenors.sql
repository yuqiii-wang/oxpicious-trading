-- The hedge_pairs DEBT mode's published STANDARD tenors per ChinaBond curve
-- (bond_tenor codes <= std_max_code, excluding the composite mean buckets
-- 32..34). Used by DebtPairInputs to compute the exact mean maturity in years
-- for composite mean legs (all / short <= 1y / long > 1y) when building their
-- constant-duration bond price images.
-- args:
--   std_max_code: value smallint — highest standard bond_tenor code (50y = 31)
    SELECT k.code AS curve,
           l.label AS tenor
    FROM static.debt_classification k
    JOIN static.label_dim l
      ON l.domain = 'bond_tenor'
     AND l.code <= {{std_max_code}}::smallint
    WHERE k.credit_curve IS NULL
      AND EXISTS (
          SELECT 1
          FROM information_schema.columns col
          WHERE col.table_schema = 'stats'
            AND col.table_name = 'debt_treasury'
            AND col.column_name = 'cb_' || l.label)
    UNION ALL
    SELECT DISTINCT k.code AS curve,
           l.label AS tenor
    FROM stats.debt_credit_curve c
    JOIN static.debt_classification k
      ON k.credit_curve = c.credit_curve
    JOIN static.label_dim l
      ON l.domain = 'bond_tenor'
     AND l.code = c.tenor
    WHERE c.tenor <= {{std_max_code}}::smallint
      AND c.yield_pct IS NOT NULL
    ORDER BY curve ASC, tenor ASC
