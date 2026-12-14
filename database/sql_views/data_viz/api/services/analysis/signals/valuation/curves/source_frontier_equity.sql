-- Valuation CURVES — the EQUITY source frontier of ONE security for one
-- valuation type: the date the level rule's curve must reach to be up
-- to date. The page's ad-hoc run button (AnalysisRunButton) shows when
-- the curve is absent or ends before this date: the nightly computes
-- only the IMPORTANT codes, a code outside that scope is computed on
-- demand.
--   valuation_type 0 (pe):       analysis.pe's newest dated PE.
--   valuation_type 3 (pe_ratio): analysis.pe_ratio's newest dated
--     ratio — its own frontier, weekly-cadenced by the benchmark leg
--     (000001's PE publishes on the CSIndex cadence), never the PE's.
--   valuation_type 4 (equity_bond_premium): the pe ⋈ treasury join's
--     newest dated row for the security — the premium curve exists
--     where BOTH the PE and the risk-free leg (config ERP_TREASURY_COL,
--     the 10Y CGB yield) publish, so its frontier is the join's, the
--     treasury leg gating it (stats.debt_treasury lands T-1: the
--     premium frontier trails the PE's by a day on the newest bars).
-- Serves GET /api/analysis/signals/valuation/curves (source_last_date)
-- args:
--   sec_type:       value smallint — static.label_dim 'sec_type' code
--   codes:          value text[] — the security's STORED code forms (a
--                   stock's bare pick = its suffix variants; etf / index
--                   / industry keys are one form)
--   valuation_type: value smallint — 0 pe / 3 pe_ratio /
--                   4 equity_bond_premium
--   benchmark:      fragment — the risk-free leg's column name
--                   (t.{{benchmark}}; config ERP_TREASURY_COL)
    SELECT MAX(p.date) AS source_last_date
    FROM (
        SELECT s.date
        FROM analysis.pe s
        WHERE s.sec_type = {{sec_type}}::smallint
          AND s.code = ANY({{codes}}::text[])
          AND s.pe IS NOT NULL
          AND {{valuation_type}}::smallint = 0
        UNION ALL
        SELECT s.date
        FROM analysis.pe_ratio s
        WHERE s.sec_type = {{sec_type}}::smallint
          AND s.code = ANY({{codes}}::text[])
          AND s.pe_ratio IS NOT NULL
          AND {{valuation_type}}::smallint = 3
        UNION ALL
        SELECT s.date
        FROM analysis.pe s
        JOIN stats.debt_treasury t ON t.date = s.date
        WHERE s.sec_type = {{sec_type}}::smallint
          AND s.code = ANY({{codes}}::text[])
          AND s.pe IS NOT NULL
          AND t.{{benchmark}} IS NOT NULL
          AND {{valuation_type}}::smallint = 4
    ) p
