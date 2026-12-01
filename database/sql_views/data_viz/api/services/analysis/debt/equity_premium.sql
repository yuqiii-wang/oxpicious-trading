-- Debt analytics — one index's full daily equity-bond risk premium
-- series (股债性价比): the earnings yield over the 10Y CGB yield with
-- its rolling 3-year channel and expanding percentile rank. The UI
-- slices via dataZoom — the whole history is served.
-- Serves GET /api/analysis/debt/equity-premium
-- args:
--   code: value text — the index code
    SELECT ep.date,
           ep.code,
           ep.pe,
           ep.earnings_yield,
           ep.cb_10y,
           ep.erp,
           ep.erp_mean_756,
           ep.erp_std_756,
           ep.erp_z_756,
           ep.erp_pct_rank
    FROM analysis.debt_equity_premium ep
    WHERE ep.code = {{code}}::text
    ORDER BY ep.date ASC
