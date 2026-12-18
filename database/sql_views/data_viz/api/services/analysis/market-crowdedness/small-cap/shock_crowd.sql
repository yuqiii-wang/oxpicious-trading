-- Market Crowdedness small-cap rotation — the CROWD x SHOCK study
-- (2026-12-17, user-directed "study on large cap crowdedness and
-- broadmarket significant rise or fall how small cap index would
-- perform"; two-comparator contract 2026-12-17 "should study small cap
-- vs large cap, and small cap vs broadmarket index"): the forward
-- performance of the 中小盘 composite in each cell of (broad shock x
-- large-cap crowd state), read-time pooled over the trailing 1260 rows
-- (the house 5y lookback cap, anchored at the stored series' newest
-- date). Each cell carries the excess against BOTH comparators — the
-- large-cap read (where the crowd-conditioned story holds) and the
-- broad-market read (where it inverts: the study's size-rotation
-- conclusion).
--
--   shock — the LARGE-CAP day (沪深300, the crowd gauge pool's own
--     index) is SIGNIFICANT when its stored large_z vs the trailing
--     250-row (1-year) sigma breaches +/- 2.0 (config.SHOCK_Z; the raw
--     large_z is the pipeline-stored quantity). sig_rise / sig_fall are
--     the plain boolean buckets; both FALSE = the normal-day baseline.
--   crowd — the stored is_crowd_event (the gauge at >= its 80th
--     percentile); rows without a crowd reading cannot be classified
--     and are excluded.
--   forward — the pipeline-stored fwd_excess_<large|market>_5/20 (the
--     rotation question's answer per comparator) and fwd_<large|
--     market>_20 (what the comparator did — the absolute leg; the
--     theme's absolute forward ≈ excess + comparator). NULLs
--     (unrealized horizons) are skipped by AVG.
--
-- Measured 5y at +/-2.0 (trailing 1260): crowd-ON sig-fall cushions
-- vs large cap (+0.4% fwd20 excess), crowd-OFF sig-rise runs (+0.8%),
-- and the crowd-ON baseline doubles the crowd-OFF one vs large cap
-- (+0.54% vs +0.16%) — while vs the broad market the ON baseline
-- INVERTS (-0.12% vs -0.06%): the size-rotation read, on the page.
-- Serves GET /api/analysis/market-crowdedness/small-cap
-- args: (none)
WITH w AS (
    SELECT is_crowd_event, large_z,
           fwd_excess_large_5, fwd_excess_large_20,
           fwd_excess_market_5, fwd_excess_market_20,
           fwd_large_20, fwd_market_20
    FROM analysis.smallcap_rotation
    ORDER BY date DESC
    LIMIT 1260
)
SELECT (large_z >= 2.0) AS sig_rise,
       (large_z <= -2.0) AS sig_fall,
       is_crowd_event AS crowd,
       COUNT(*) AS n,
       AVG(fwd_excess_large_5)  AS fwd_excess_large_5_mean,
       AVG(fwd_excess_large_20) AS fwd_excess_large_20_mean,
       AVG(fwd_excess_market_5)  AS fwd_excess_market_5_mean,
       AVG(fwd_excess_market_20) AS fwd_excess_market_20_mean,
       AVG(fwd_large_20) AS fwd_large_20_mean,
       AVG(fwd_market_20) AS fwd_market_20_mean
FROM w
WHERE large_z IS NOT NULL
  AND is_crowd_event IS NOT NULL
GROUP BY (large_z >= 2.0), (large_z <= -2.0), is_crowd_event
ORDER BY sig_rise DESC, sig_fall DESC, crowd DESC
