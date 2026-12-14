-- Debt analytics — the treasury-curve PCA factor panel per trading day:
-- the cumulative level / slope / curvature scores (percentage points),
-- the slope factor's share of the daily yield-change variance and the
-- three factors' combined (top-3) share — the evidenced slice (the
-- near-constant level / curvature shares and the loadings table were
-- removed 2026-12-06). The UI slices via dataZoom — the whole history
-- is served.
-- Serves GET /api/analysis/debt/curve-pca
-- args: none
    SELECT p.date,
           p.level,
           p.slope,
           p.curvature,
           p.var_share_slope,
           p.var_share_top3
    FROM analysis.debt_curve_pca p
    ORDER BY p.date ASC
