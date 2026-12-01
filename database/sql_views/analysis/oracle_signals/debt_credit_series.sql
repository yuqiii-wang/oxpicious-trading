-- Oracle pipeline (analysis.oracle_signals) — the DEBT run's CREDIT
-- yield series: the ChinaBond credit curves (stats.debt_credit_curve,
-- LONG format) at the run's (curve, tenor) pairs, the yield in % (the
-- LEVEL; the treasury curve reads debt_treasury_series instead). One
-- row per (date, curve, tenor); the curve and tenor ride as their
-- label_dim codes (credit_curve / bond_tenor), decoded host-side
-- through _common.labels into the 'cgb_10y'-shape series keys.
-- args:
--   curve_codes: value smallint[] — the credit_curve label codes
--   tenor_codes: value smallint[] — the bond_tenor label codes
        SELECT extract(epoch from date)::float8 AS date,
               credit_curve              AS curve_code,
               tenor                     AS tenor_code,
               yield_pct::float8         AS yld
        FROM stats.debt_credit_curve
        WHERE credit_curve = ANY({{curve_codes}}::smallint[])
          AND tenor = ANY({{tenor_codes}}::smallint[])
          AND yield_pct IS NOT NULL
        ORDER BY date ASC
