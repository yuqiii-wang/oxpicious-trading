-- Vol-index statistics — the VIX statistical guide (2026-12-09), one row
-- per (underlying_code, date) of analysis.options_vol_index_stats: the
-- constant-90d VIX3M twin of the 30d vol index with the 30/90 term-
-- structure ratio, the 20-session realized vol and the volatility risk
-- premium (VIX - RV), the rolling z-scores (20d / 60d) and the trailing-
-- year percentile rank. `underlying` optional — omitting it returns every
-- underlying's series. Serves GET /api/analysis/options/vol-index-stats.
-- args:
--   where_clause: fragment — optional scope WHERE
--     ("WHERE underlying_code = $1" plus date bounds) or ""
    SELECT date, underlying_code,
           vol_index_90d, dte_near_90d, dte_far_90d, term_ratio_30_90,
           rv_20, vrp_20, vol_z_20, vol_z_60, vol_pct_rank_252
    FROM analysis.options_vol_index_stats
    {{where_clause}}
    ORDER BY date ASC, underlying_code ASC
