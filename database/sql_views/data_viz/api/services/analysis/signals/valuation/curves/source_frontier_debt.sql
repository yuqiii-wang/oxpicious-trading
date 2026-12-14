-- Valuation CURVES — the DEBT source frontier of ONE '<curve>_<tenor>'
-- series for one valuation type: the date the rule's curve must reach
-- to be up to date (the page's ad-hoc run button's freshness test).
--   valuation_type 1 (spread_treasury): the curve's newest dated credit
--     spread (stats.debt_credit_curve.spread_pct) — NULL for the
--     treasury curve itself (it has no spread to itself, so it never
--     carries this curve and the page shows no run button).
--   valuation_type 2 (spread_policy): the scope's own newest policy-
--     spread date — the ChinaBond series publish on common curve dates
--     (the daily check's date-grain frontier).
--   valuation_type 5 (bond_equity_premium): the scope's own newest
--     reverse-premium date — the same date-grain shape as type 2 (the
--     premium's yield registry + the benchmark-PE join is the debt
--     step's in-memory construction; re-deriving its admission here
--     would drift — the series publish on common curve dates).
-- Serves GET /api/analysis/signals/valuation/curves (source_last_date)
-- args:
--   curve:           value text — the bare curve label ('cgb', 'ncd_aaa')
--   valuation_type:  value smallint — static.label_dim 'valuation_type' code
    SELECT MAX(s.d) AS source_last_date
    FROM (
        SELECT c.date AS d
        FROM stats.debt_credit_curve c
        JOIN static.debt_classification k ON k.credit_curve = c.credit_curve
        WHERE {{valuation_type}}::smallint = 1
          AND k.code = {{curve}}::text
          AND c.spread_pct IS NOT NULL
        UNION ALL
        SELECT v.date AS d
        FROM analysis_signals.valuation v
        WHERE {{valuation_type}}::smallint = 2
          AND v.sec_type = 4
          AND v.valuation_type = 2
        UNION ALL
        SELECT v.date AS d
        FROM analysis_signals.valuation v
        WHERE {{valuation_type}}::smallint = 5
          AND v.sec_type = 4
          AND v.valuation_type = 5
    ) s
