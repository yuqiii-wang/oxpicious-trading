-- Daily data check — analysis_daily step 31
-- (analysis.smallcap_rotation): analysis.smallcap_rotation max(date)
-- vs the study's own source frontier — LEAST(the 沪深300 pool's
-- crowdedness frontier from analysis.market_crowdedness sec_type=1,
-- the benchmark's close frontier from stats.index_basic_stats). A
-- lagging row means the nightly rotation pass stopped. STRICT (0-day):
-- both sources fill in the same nightly pass, compared at 07:00 the
-- morning after.
-- Serves analysis.smallcap_rotation (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per lagging series).
-- args: none
SELECT 'rotation'::text AS code,
       (SELECT MAX(date) FROM analysis.smallcap_rotation) AS latest_date,
       LEAST(
           (SELECT MAX(date) FROM analysis.market_crowdedness
            WHERE sec_type = 1 AND code = '000300'),
           (SELECT MAX(date) FROM stats.index_basic_stats
            WHERE code = '000300' AND close IS NOT NULL)
       ) AS frontier_date
WHERE (SELECT MAX(date) FROM analysis.smallcap_rotation) IS NULL
   OR (SELECT MAX(date) FROM analysis.smallcap_rotation) < LEAST(
           (SELECT MAX(date) FROM analysis.market_crowdedness
            WHERE sec_type = 1 AND code = '000300'),
           (SELECT MAX(date) FROM stats.index_basic_stats
            WHERE code = '000300' AND close IS NOT NULL))
