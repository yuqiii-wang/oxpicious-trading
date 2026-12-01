-- Debt analytics — the level / slope / curvature factor loadings per
-- tenor (the curve's shape view of the PCA) on ONE date: the latest row
-- on or before the as-of date. Tenor decodes through the label index.
-- Serves GET /api/analysis/debt/curve-pca/loadings
-- args:
--   on_or_before: value date — the as-of date (the route defaults it to today)
--   tenor_decode: fragment — labelDecodeSql("bond_tenor", "l.tenor")
    SELECT l.date,
           {{tenor_decode}} AS tenor,
           l.level_load,
           l.slope_load,
           l.curvature_load
    FROM analysis.debt_curve_pca_loadings l
    WHERE l.date = (SELECT max(x.date)
                      FROM analysis.debt_curve_pca_loadings x
                     WHERE x.date <= {{on_or_before}}::date)
    ORDER BY l.tenor ASC
