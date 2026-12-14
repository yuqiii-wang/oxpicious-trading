-- Option-wall + gamma-exposure headline — the options-walls statistical
-- guide (2026-12-09), one row per (underlying_code, date) of
-- analysis.options_wall_gex_stats: the near-term (<= 45 DTE) call / put
-- wall strikes with their OI, normalized distance from spot and
-- day-over-day OI change, the whole-chain call / put / net GEX, and the
-- gamma-pin strike. Prices are in the RAW strike scale (CFFEX index
-- points; ETF venues the x1000 厘 scale — the same scale the page's
-- snapshot strikes carry). `underlying` optional — omitting it returns
-- every underlying's series. Serves GET /api/analysis/options/wall-gex-stats.
-- args:
--   where_clause: fragment — optional scope WHERE
--     ("WHERE underlying_code = $1" plus date bounds) or ""
    SELECT date, underlying_code, spot,
           call_wall_strike, call_wall_oi, put_wall_strike, put_wall_oi,
           call_wall_dist_pct, put_wall_dist_pct,
           call_wall_oi_delta_1d, call_wall_oi_chg_pct_1d,
           put_wall_oi_delta_1d, put_wall_oi_chg_pct_1d,
           net_gex, call_gex, put_gex,
           gamma_wall_strike, gamma_wall_gex, gamma_wall_dist_pct,
           n_strikes_45d
    FROM analysis.options_wall_gex_stats
    {{where_clause}}
    ORDER BY date ASC, underlying_code ASC
