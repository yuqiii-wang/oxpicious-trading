-- Macro analytics — the daily US / global macro moves into each ChinaBond
-- curve date with the CN rates answers (外盘与利率日度传导): the overnight
-- SPX / IXIC / DXY / Bitcoin / gold / silver / crude moves and the US 2Y
-- / 10Y yield changes (sessions labelled in [prev row date, date)), the
-- CGB 10Y / 30Y daily changes, the rolling US → CN 10Y rates pass-through,
-- the CN-US 10Y spread, the SGE Au99.99 / Ag99.99 day returns and their
-- rolling COMEX gold / silver pass-through, the 2s10s 20-row change and
-- the OMO / repo liquidity gauges. The UI slices via dataZoom — the
-- whole history is served.
-- Serves GET /api/analysis/macro/market-daily
-- args: none
    SELECT d.date,
           d.spx_overnight_pct,
           d.ixic_overnight_pct,
           d.dxy_overnight_pct,
           d.btc_overnight_pct,
           d.gc_overnight_pct,
           d.si_overnight_pct,
           d.cl_overnight_pct,
           d.us10_overnight_bp,
           d.us2_overnight_bp,
           d.cn10_day_bp,
           d.cn30_day_bp,
           d.pt_corr_120,
           d.pt_corr_250,
           d.pt_beta_250,
           d.cn_us_spread_10y,
           d.sge_ret_pct,
           d.sge_ret_ag_pct,
           d.au_corr_120,
           d.au_beta_120,
           d.ag_corr_120,
           d.ag_beta_120,
           d.d2s10s_20d_bp,
           d.fdr007_omo7d_gap_bp,
           d.repo_outstanding
    FROM analysis.macro_market_daily d
    ORDER BY d.date ASC
