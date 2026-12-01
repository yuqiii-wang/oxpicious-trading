-- The hedge_pairs DEBT mode's CREDIT yield legs (2026-11-29,
-- user-directed "besides treasury, there are other types of debt,
-- study them"): the ChinaBond credit curves (stats.debt_credit_curve,
-- LONG format) at the legs' (curve, tenor) pairs — the LEVEL, in % (the
-- treasury legs read debt_yield_curve instead). One row per (date,
-- curve, tenor); the curve and tenor ride as their label_dim codes
-- (credit_curve / bond_tenor), decoded host-side through
-- _common.labels. The fetch maps each leg's level into a
-- constant-duration total-return image for the pair's return math
-- (r = y_prev/252/100 − D_mod·Δy/100, the par-bond duration at the
-- leg's own tenor).
-- args:
--   curve_codes: value smallint[] — the credit_curve label codes
--   tenor_codes: value smallint[] — the bond_tenor label codes
        SELECT extract(epoch from date)::float8 AS date,
               credit_curve               AS curve_code,
               tenor                      AS tenor_code,
               yield_pct::float8          AS yld
        FROM stats.debt_credit_curve
        WHERE credit_curve = ANY({{curve_codes}}::smallint[])
          AND tenor = ANY({{tenor_codes}}::smallint[])
          AND yield_pct IS NOT NULL
        ORDER BY date ASC
