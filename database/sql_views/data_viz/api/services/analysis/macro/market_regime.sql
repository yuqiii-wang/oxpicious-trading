-- Macro analytics — the US → CN macro transmission regime per calendar
-- half-year (外盘传导机制), keyed by the half-year's first trading day:
-- the cross-index medians of the within-period corr of the overnight
-- S&P 500 move with each CN index's open gap / day / open→close return,
-- the other drivers' medians, the US → CN 10Y rates pass-through, the
-- stock-bond see-saw, the CN vol regime, the US / global co-movements,
-- the term / CN-US spreads and the curve lead record. The whole history
-- is served (~30 rows).
-- Serves GET /api/analysis/macro/market-regime
-- args: none
    SELECT r.date,
           r.end_date,
           r.n_codes,
           r.n_sessions,
           r.spx_corr_gap_median,
           r.spx_corr_close_median,
           r.spx_corr_intraday_median,
           r.spx_corr_close_share_pos,
           r.spx_beta_gap_median,
           r.ixic_corr_close_median,
           r.dxy_corr_close_median,
           r.us10_corr_close_median,
           r.btc_corr_close_median,
           r.us10_to_cn10_corr,
           r.us10_to_cn10_beta,
           r.cn_seesaw_corr_median,
           r.cn_vol_median_pct,
           r.us_spx_us10y_corr,
           r.gc_us10y_corr,
           r.gc_dxy_corr,
           r.btc_ixic_corr,
           r.term_spread_2s10s_mean_bp,
           r.cn_us_spread_10y_mean_pp,
           r.curve20_lead_corr_median,
           r.curve20_lead_share_pos
    FROM analysis.macro_market_regime r
    ORDER BY r.date ASC
