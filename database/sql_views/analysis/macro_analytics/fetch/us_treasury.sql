-- Macro analytics pipeline (analysis.macro_analytics) — the US Treasury
-- daily par yields at 2Y / 10Y and the 2s10s term spread (stats.us_treasury,
-- the stats.us_macro_identity US banking-day calendar; each row carries
-- its US TRADE DATE — the overnight window rule). The series names are
-- the pipeline's config keys (us2 / us10 / d2s10s).
-- args: none
    SELECT extract(epoch from u.date)::float8 AS date_epoch,
           u.us_2y::float8             AS us2,
           u.us_10y::float8            AS us10,
           u.term_spread_2s10s::float8 AS d2s10s
    FROM stats.us_treasury u
    ORDER BY u.date
