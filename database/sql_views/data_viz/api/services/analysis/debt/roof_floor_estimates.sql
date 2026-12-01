-- Debt analytics — ONE series' (curve x tenor) roof/floor LEVEL
-- ESTIMATES (analysis.debt_roof_floor_estimates at the picked series),
-- pivoted per (method, window) off the table's own dates — the
-- estimates rows carry the yield level themselves (yield_pct), so the
-- view self-spines and stays index-aligned with the roof-floor lines
-- response (both tables build off the same registry + sessions). The
-- pivot FILTER columns and the final-SELECT field list are fragment
-- args — the ESTIMATE pivot reuses the MA-Spread builders
-- (rfEstimatePivotSql / rfEstimateSelectSql, keyed by the SHARED
-- static.label_dim 'roof_floor_method' codes).
-- Serves GET /api/analysis/debt/roof-floor (metrics=estimates)
-- args:
--   code: value text — the curve key (static.debt_classification.code)
--   tenor: value smallint — the 'bond_tenor' label code
--   estimate_pivot: fragment — rfEstimatePivotSql() per-(method, window)
--   estimate_select: fragment — rfEstimateSelectSql() est.<field> list
    WITH est AS MATERIALIZED (
      SELECT e.date, {{estimate_pivot}}
      FROM analysis.debt_roof_floor_estimates e
      WHERE e.curve = {{code}}::text
        AND e.tenor = {{tenor}}::smallint
      GROUP BY e.date
    )
    SELECT est.date, {{estimate_select}}
    FROM est
    ORDER BY est.date ASC
