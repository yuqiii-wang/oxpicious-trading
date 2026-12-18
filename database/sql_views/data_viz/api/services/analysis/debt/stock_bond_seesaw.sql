-- Debt analytics — one index's full daily stock-bond see-saw series
-- (股债跷跷板): the index close with the 1Y / 5Y / 10Y / 30Y CGB yields,
-- the index return and each tenor's yield change, the rolling
-- correlation / beta per tenor per window (20 / 60 / 120 rows), and the
-- expanding and year-to-date correlations. The UI slices via dataZoom —
-- the whole history is served.
-- Serves GET /api/analysis/debt/stock-bond-seesaw
-- args:
--   code: value text — the index code
    SELECT s.date,
           s.code,
           s.close,
           s.cb_1y,
           s.cb_5y,
           s.cb_10y,
           s.cb_30y,
           s.ret_pct,
           s.dy_1y_bp,
           s.dy_5y_bp,
           s.dy_10y_bp,
           s.dy_30y_bp,
           s.corr_1y_20,
           s.corr_1y_60,
           s.corr_1y_120,
           s.corr_5y_20,
           s.corr_5y_60,
           s.corr_5y_120,
           s.corr_10y_20,
           s.corr_10y_60,
           s.corr_10y_120,
           s.corr_30y_20,
           s.corr_30y_60,
           s.corr_30y_120,
           s.beta_1y_20,
           s.beta_1y_60,
           s.beta_1y_120,
           s.beta_5y_20,
           s.beta_5y_60,
           s.beta_5y_120,
           s.beta_10y_20,
           s.beta_10y_60,
           s.beta_10y_120,
           s.beta_30y_20,
           s.beta_30y_60,
           s.beta_30y_120,
           s.corr_1y_1260,
           s.corr_5y_1260,
           s.corr_10y_1260,
           s.corr_30y_1260,
           s.ytd_corr_1y,
           s.ytd_corr_5y,
           s.ytd_corr_10y,
           s.ytd_corr_30y
    FROM analysis.debt_stock_bond_seesaw s
    WHERE s.code = {{code}}::text
    ORDER BY s.date ASC
