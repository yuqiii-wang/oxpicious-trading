-- Published standard tenors (code <= std_max_code) per ChinaBond curve
-- from analysis.debt_roof_floor_lines (period 60). Used to compute the
-- effective par-bond maturity of composite mean tenors ('all'/'short'/'long')
-- identically to _hedge_pairs_debt.effective_maturity.
-- Executed by strategy/_common/debt_series.py.
-- args:
--   curves: value text[] — static.debt_classification.code keys
--   std_max_code: value smallint — BOND_TENOR_STD_MAX_CODE (31)
    SELECT DISTINCT l.curve, tl.label AS tenor
    FROM analysis.debt_roof_floor_lines l
    JOIN static.label_dim tl
      ON tl.domain = 'bond_tenor' AND tl.code = l.tenor
    WHERE l.period = 60
      AND l.curve = ANY({{curves}}::text[])
      AND l.tenor <= {{std_max_code}}::smallint
    ORDER BY l.curve ASC, tl.label ASC
