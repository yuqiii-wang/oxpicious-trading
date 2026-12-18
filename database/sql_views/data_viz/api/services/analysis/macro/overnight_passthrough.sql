-- Macro analytics — one index's full overnight pass-through series
-- (隔夜外盘传导): the index close with the US / global overnight window
-- moves (the sessions labelled in [prev bar date, date) — the
-- information known at the CN open: SPX / IXIC / DXY / gold / Bitcoin
-- log % and the US 10Y yield change in bp), the open gap / day /
-- open→close log returns, the rolling corr / beta per window (60 / 120 /
-- 250 rows), the expanding and year-to-date correlations, the other
-- drivers' expanding correlations, and the 2s10s curve lead record. The
-- UI slices via dataZoom — the whole history is served.
-- Serves GET /api/analysis/macro/overnight-passthrough
-- args:
--   code: value text — the index code
    SELECT p.date,
           p.code,
           p.close,
           p.spx_overnight_pct,
           p.ixic_overnight_pct,
           p.dxy_overnight_pct,
           p.us10_overnight_bp,
           p.gc_overnight_pct,
           p.btc_overnight_pct,
           p.open_gap_pct,
           p.ret_pct,
           p.intraday_pct,
           p.corr_gap_60,
           p.corr_gap_120,
           p.corr_gap_250,
           p.beta_gap_60,
           p.beta_gap_120,
           p.beta_gap_250,
           p.corr_close_60,
           p.corr_close_120,
           p.corr_close_250,
           p.corr_intraday_60,
           p.corr_intraday_120,
           p.corr_intraday_250,
           p.corr_gap_1260,
           p.beta_gap_1260,
           p.corr_close_1260,
           p.corr_intraday_1260,
           p.corr_close_ixic_1260,
           p.corr_close_dxy_1260,
           p.corr_close_us10_1260,
           p.corr_close_gc_1260,
           p.corr_close_btc_1260,
           p.ytd_corr_gap,
           p.ytd_corr_close,
           p.d2s10s_20d_bp,
           p.lead_corr_250,
           p.lead_corr_1260
    FROM analysis.macro_overnight_passthrough p
    WHERE p.code = {{code}}::text
      -- the 5y lookback cap (2026-12-15): the served history is the
      -- trailing 5y of the index's own latest row
      AND p.date >= (SELECT max(p2.date) - interval '5 years'
                     FROM analysis.macro_overnight_passthrough p2
                     WHERE p2.code = p.code)
    ORDER BY p.date ASC
