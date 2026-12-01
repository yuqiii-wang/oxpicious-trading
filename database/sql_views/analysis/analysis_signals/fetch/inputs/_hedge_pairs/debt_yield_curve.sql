-- The hedge_pairs DEBT mode's TREASURY yield legs — the ChinaBond treasury
-- curve (stats.debt_treasury) at one leg's tenor (config
-- HP_DEBT_YIELD_LEGS; cb_10y is also analysis.debt_equity_premium's
-- risk-free leg; the credit legs read debt_credit_curve instead). The
-- LEVEL is the curve (plotted, witnessed); the fetch maps it into a
-- constant-duration total-return image for the pair's return math
-- (r = y_prev/252/100 − D_mod·Δy/100). One row per trading day; the
-- yield in %.
-- args:
--   tenor_col: fragment — the cb_<tenor> column (stats.debt_treasury)
        SELECT extract(epoch from date)::float8 AS date,
               {{tenor_col}}::float8 AS yld
        FROM stats.debt_treasury
        WHERE {{tenor_col}} IS NOT NULL
        ORDER BY date ASC
