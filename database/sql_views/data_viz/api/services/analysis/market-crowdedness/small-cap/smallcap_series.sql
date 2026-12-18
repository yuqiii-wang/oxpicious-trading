-- Market Crowdedness small-cap mode — the full rotation study series
-- (analysis.smallcap_rotation, built by analysis.smallcap_rotation):
-- the 中小盘 strategy theme's equal-weight composite vs BOTH its
-- comparators (2026-12-17, user-directed "should study small cap vs
-- large cap, and small cap vs broadmarket index") — the large-cap
-- index 沪深300 (large_ret / rel_ret_large / large_z ... also the
-- crowd gauge pool) and the broad-market index 上证指数 (market_ret /
-- rel_ret_market / market_z ...) — beside the large-cap crowd gauge
-- (crowd_large / crowd_large_pct / is_crowd_event), the per-comparator
-- forward excess columns, the ROLLING spreads (spread_large /
-- spread_market, the trailing 120-row rebase gaps), the rot20 rolls
-- and the shock z-scores. One row per trading date, oldest first.
--
-- The BROADMARKET leg is parameterized (2026-12-17 pair selection +
-- "on selected index from classification nav, the 中小盘 rotation does
-- not render the corresponding index"; the SEED family BROAD_SSE's
-- flagship IS the stored 上证指数, so the seed pick sends NO override):
--   • {{industry_id}} ('' = none) names a 宽基/BROAD family — its
--     equal-weight member-return composite is leg_ret (read-time, the
--     same construction theme_ret uses; the UI falls back to the
--     stored market_ret when NULL).
--   • {{benchmark_code}} ('' = none) overrides the broadmarket leg
--     with ONE index's own daily returns (an L3 index pick in a 宽基
--     family).
--   • {{theme_code}} ('' = none) overrides the SUBJECT leg the same
--     way (an L3 index pick in the 中小盘 theme) — the returned
--     theme_ret is then that index's own return series (NULL before
--     the index lists; the UI rebases from its first row). The stored
--     composite stays the default.
-- The overrides ride FRAGMENT args the service composes ({{theme_ret}},
-- {{leg_ret_expr}}, {{extra_joins}}): the override CTEs are present but
-- UNREFERENCED when inactive, so the planner never executes them. The
-- stored study columns (both comparators' families) are untouched.
-- Serves GET /api/analysis/market-crowdedness/small-cap
-- args:
--   industry_id: value text — the broadmarket family's classification id ('' = none)
--   benchmark_code: value text — the broadmarket-leg index override ('' = none)
--   theme_code: value text — the subject-leg index override ('' = none)
--   theme_ret: fragment — "d.theme_ret" | "tcr.ret"
--   leg_ret_expr: fragment — "leg.leg_ret" | "COALESCE(bmr.ret, leg.leg_ret)"
--   extra_joins: fragment — "" | the benchmark/theme override LEFT JOINs
WITH leg_members AS (
    SELECT sc.code
    FROM stats.sec_classification sc
    WHERE sc.type = 'index'
      AND sc.is_active = TRUE
      AND sc.is_industry_not_strategy = FALSE
      AND sc.industry_id = {{industry_id}}
      AND NOT COALESCE(sc.is_dummy, FALSE)
),
leg_rets AS (
    SELECT b.date,
           (b.close / NULLIF(LAG(b.close) OVER (PARTITION BY b.code ORDER BY b.date), 0) - 1.0) AS ret
    FROM stats.index_basic_stats b
    JOIN leg_members lm ON lm.code = b.code
    WHERE b.close IS NOT NULL
),
leg AS (
    SELECT date, AVG(ret) AS leg_ret, COUNT(ret) AS leg_n
    FROM leg_rets
    GROUP BY date
),
benchmark_code_rets AS (
    SELECT b.date,
           (b.close / NULLIF(LAG(b.close) OVER (PARTITION BY b.code ORDER BY b.date), 0) - 1.0) AS ret
    FROM stats.index_basic_stats b
    WHERE b.code = {{benchmark_code}}
      AND {{benchmark_code}} <> ''
      AND b.close IS NOT NULL
),
theme_code_rets AS (
    SELECT b.date,
           (b.close / NULLIF(LAG(b.close) OVER (PARTITION BY b.code ORDER BY b.date), 0) - 1.0) AS ret
    FROM stats.index_basic_stats b
    WHERE b.code = {{theme_code}}
      AND {{theme_code}} <> ''
      AND b.close IS NOT NULL
)
SELECT d.date,
       {{theme_ret}} AS theme_ret,
       d.theme_vol_20,
       d.theme_n,
       d.theme_members,
       d.large_ret,
       d.rel_ret_large,
       d.large_vol_20,
       d.large_z,
       d.market_ret,
       d.market_vol_20,
       d.market_z,
       {{leg_ret_expr}} AS leg_ret,
       leg.leg_n,
       d.crowd_large,
       d.crowd_large_pct,
       d.is_crowd_event,
       d.fwd_excess_large_5,
       d.fwd_excess_large_10,
       d.fwd_excess_large_20,
       d.fwd_excess_large_60,
       d.fwd_excess_market_5,
       d.fwd_excess_market_10,
       d.fwd_excess_market_20,
       d.fwd_excess_market_60,
       d.spread_large,
       d.spread_market,
       d.rot20_large,
       d.rot20_market,
       d.fwd_large_5,
       d.fwd_large_20,
       d.fwd_market_5,
       d.fwd_market_20
FROM analysis.smallcap_rotation d
LEFT JOIN leg ON leg.date = d.date
{{extra_joins}}
ORDER BY d.date ASC
