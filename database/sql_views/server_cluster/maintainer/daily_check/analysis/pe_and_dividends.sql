-- Daily data check — analysis_daily step 3 (analysis.pe_and_dividends):
-- analysis.pe / analysis.dividends / analysis.pe_ratio max(date) per
-- sec_type vs that sec_type's identity table
-- (stats.{etf,index,stock,industry}_identity — the SEC_TYPE_IDENTITY_TABLE
-- frontier the module's own _detect_missing_dates uses). A lagging row
-- means the nightly PE/dividend pass stopped for that sec_type.
-- Cadence: dividends and pe:etf / pe:stock are STRICT (0-day) — both
-- build from the identity dates in the same nightly pass, compared at
-- 07:00 the morning after. pe:index / pe:industry are WEEKLY-sourced
-- (the CSIndex peg series — the only pe source those two have — merges
-- weekly via downloads.index.csindex.pe -> builds.index ->
-- builds.industry, and the module's pe-stage gate skips the stage until
-- new source pe lands), so they carry a 10-calendar-day slack: under
-- the weekly cadence the lag stays under ~8 days even with the publish
-- lag + a weekend; beyond it the weekly chain genuinely stopped.
-- pe_ratio:* carry the same 10-day slack for ALL sec_types: a ratio row
-- needs BOTH legs' pe on the date, and the benchmark leg (the SSE
-- Composite — an index) is weekly-sourced itself, so every sec_type's
-- ratio frontier trails by the same weekly cadence; its frontier is
-- LEAST(sec_type's pe frontier, benchmark's pe frontier — derived from
-- the benchmark codes the ratio table itself names), i.e. the check
-- fires only when the ratio table stopped converging within the
-- benchmark lag it inherits by design.
-- Serves analysis.pe_and_dividends (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per lagging (target, sec_type)).
-- args: none
WITH bench_frontier AS (
    -- the ratio benchmark's own pe frontier (the benchmark codes the
    -- ratio table itself names — one benchmark today: 000001)
    SELECT MAX(b.date) AS bench_max
    FROM analysis.pe b
    WHERE b.sec_type = 1
      AND b.code IN (SELECT DISTINCT benchmark_code FROM analysis.pe_ratio)
)
SELECT *
FROM (
    SELECT 'pe:etf'::text AS code,
           (SELECT MAX(date) FROM analysis.pe WHERE sec_type = 0) AS latest_date,
           (SELECT MAX(date) FROM stats.etf_identity) AS frontier_date
    UNION ALL
    SELECT 'pe:index',
           (SELECT MAX(date) FROM analysis.pe WHERE sec_type = 1),
           (SELECT MAX(date) FROM stats.index_identity)
    UNION ALL
    SELECT 'pe:stock',
           (SELECT MAX(date) FROM analysis.pe WHERE sec_type = 2),
           (SELECT MAX(date) FROM stats.stock_identity)
    UNION ALL
    SELECT 'pe:industry',
           (SELECT MAX(date) FROM analysis.pe WHERE sec_type = 3),
           (SELECT MAX(date) FROM stats.industry_identity)
    UNION ALL
    SELECT 'dividends:etf',
           (SELECT MAX(date) FROM analysis.dividends WHERE sec_type = 0),
           (SELECT MAX(date) FROM stats.etf_identity)
    UNION ALL
    SELECT 'dividends:index',
           (SELECT MAX(date) FROM analysis.dividends WHERE sec_type = 1),
           (SELECT MAX(date) FROM stats.index_identity)
    UNION ALL
    SELECT 'dividends:stock',
           (SELECT MAX(date) FROM analysis.dividends WHERE sec_type = 2),
           (SELECT MAX(date) FROM stats.stock_identity)
    UNION ALL
    SELECT 'dividends:industry',
           (SELECT MAX(date) FROM analysis.dividends WHERE sec_type = 3),
           (SELECT MAX(date) FROM stats.industry_identity)
    UNION ALL
    SELECT 'pe_ratio:etf',
           (SELECT MAX(date) FROM analysis.pe_ratio WHERE sec_type = 0),
           (SELECT LEAST(
               (SELECT MAX(date) FROM analysis.pe WHERE sec_type = 0),
               (SELECT bench_max FROM bench_frontier)))
    UNION ALL
    SELECT 'pe_ratio:index',
           (SELECT MAX(date) FROM analysis.pe_ratio WHERE sec_type = 1),
           (SELECT LEAST(
               (SELECT MAX(date) FROM analysis.pe WHERE sec_type = 1),
               (SELECT bench_max FROM bench_frontier)))
    UNION ALL
    SELECT 'pe_ratio:stock',
           (SELECT MAX(date) FROM analysis.pe_ratio WHERE sec_type = 2),
           (SELECT LEAST(
               (SELECT MAX(date) FROM analysis.pe WHERE sec_type = 2),
               (SELECT bench_max FROM bench_frontier)))
    UNION ALL
    SELECT 'pe_ratio:industry',
           (SELECT MAX(date) FROM analysis.pe_ratio WHERE sec_type = 3),
           (SELECT LEAST(
               (SELECT MAX(date) FROM analysis.pe WHERE sec_type = 3),
               (SELECT bench_max FROM bench_frontier)))
) t
WHERE t.latest_date IS NULL
   OR (t.code IN ('pe:index', 'pe:industry')
       AND t.latest_date < t.frontier_date - INTERVAL '10 days')
   OR (t.code LIKE 'pe_ratio:%'
       AND t.latest_date < t.frontier_date - INTERVAL '10 days')
   OR (t.code NOT IN ('pe:index', 'pe:industry')
       AND t.code NOT LIKE 'pe_ratio:%'
       AND t.latest_date < t.frontier_date)
