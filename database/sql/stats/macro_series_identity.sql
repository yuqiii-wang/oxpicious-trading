-- ----------------------------------------------------------------------------
--  View: stats.macro_series_identity — the US + Global + CN macro series in
--  the SAME (date, code, name) identity shape as stats.{etf,index,stock}_
--  identity and stats.industry_identity, derived from the backing stats
--  tables:
--    stats.macro_identity   — the global macro daily family (Au99.99,
--                             Ag99.99, GC, SI, NG, CL, BTC, ETH)
--    stats.us_index         — the US headline equity trio + the dollar
--                             index (SPX, IXIC, DJI, DXY)
--    stats.us_treasury      — the US Treasury par yield curve, whose ONE
--                             classified series is 'ust' (every row of the
--                             date-grain wide table IS the one series)
--    stats.us_short_rate    — the US overnight rates as the two classified
--                             series 'sofr' / 'iorb' (one branch each; a
--                             row only where that rate is published)
--    stats.v_cn_macro_series— the CN macro series (the PBoC policy side:
--                             omo_rate, lpr_1y, repo_cumulative …) — one
--                             (code, date) row per observation, already in
--                             the series shape
--  Names come from stats.macro_classification (the classification IS the
--  name source — the debt_identity precedent; LEFT JOIN so an unclassified
--  code still surfaces with a NULL name).
--
--  A VIEW, not a table: the macro universe is fully derived (the
--  industry_identity precedent — an identity TABLE would duplicate the
--  backing tables and drift). The analysis consumers read it through the
--  exact identity-table contract:
--    • active-universe pre-filter (fetch_codes_with_recent_data_async),
--    • analysis missing-date detection (find_missing_analysis_dates),
--    • per-code name lookup (analysis.mov_ave_spreads_codes refresh,
--      sec-sources latest_name),
--    • the classification coverage (builds.classification's macro leaf
--      groups this view by code — ONE branch, every series covered).
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stats.v_macro_series_identity AS
SELECT i.date, i.code, c.name
FROM stats.macro_identity i
LEFT JOIN stats.macro_classification c ON c.code = i.code
UNION ALL
SELECT u.date, u.code, c.name
FROM stats.us_index u
LEFT JOIN stats.macro_classification c ON c.code = u.code
UNION ALL
SELECT t.date, 'ust' AS code, c.name
FROM stats.us_treasury t
LEFT JOIN stats.macro_classification c ON c.code = 'ust'
UNION ALL
SELECT r.date, 'sofr' AS code, c.name
FROM stats.us_short_rate r
LEFT JOIN stats.macro_classification c ON c.code = 'sofr'
WHERE r.sofr IS NOT NULL
UNION ALL
SELECT r.date, 'iorb' AS code, c.name
FROM stats.us_short_rate r
LEFT JOIN stats.macro_classification c ON c.code = 'iorb'
WHERE r.iorb IS NOT NULL
UNION ALL
SELECT s.date, s.code, c.name
FROM stats.v_cn_macro_series s
LEFT JOIN stats.macro_classification c ON c.code = s.code;

COMMENT ON VIEW stats.v_macro_series_identity IS
    'Macro series identity view: one row per (date, series code) of the US + Global + CN macro universe — stats.macro_identity (Au99.99, Ag99.99, GC, SI, NG, CL, BTC, ETH) UNION stats.us_index (SPX, IXIC, DJI, DXY) UNION the US Treasury curve as the single ''ust'' series (stats.us_treasury) UNION the US overnight rates as ''sofr'' / ''iorb'' (stats.us_short_rate) UNION the CN macro series (stats.v_cn_macro_series — the PBoC policy side: omo_rate, lpr_1y, repo_cumulative …) — reshaped to the stats.{etf,index,stock}_identity (date, code, name) contract. Names from stats.macro_classification (LEFT JOIN). Derived — never INSERT directly. Consumed by the analysis pipelines (mov_ave_spread) as sec_type ''macro'' (static.label_dim code 5) for the active-universe pre-filter, missing-date detection, and the codes-summary name lookup, and by builds.classification for the macro coverage.';
