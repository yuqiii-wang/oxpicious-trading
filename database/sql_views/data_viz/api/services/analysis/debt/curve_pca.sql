-- Debt analytics — the treasury-curve PCA factor panel per trading day:
-- the cumulative level / slope / curvature scores (percentage points)
-- and each factor's share of the daily yield-change variance. The UI
-- slices via dataZoom — the whole history is served.
-- Serves GET /api/analysis/debt/curve-pca
-- args: none
    SELECT p.date,
           p.level,
           p.slope,
           p.curvature,
           p.var_share_level,
           p.var_share_slope,
           p.var_share_curvature,
           p.var_share_top3
    FROM analysis.debt_curve_pca p
    ORDER BY p.date ASC
