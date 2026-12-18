-- Daily data check — the pe_and_dividends tables (since the 2026-12-17
-- process split: analysis.pe_and_dividends.pe, the WEEKLY PE process in
-- the analysis_weekly tier, and analysis.pe_and_dividends.dividends, the
-- MONTHLY dividends process in the analysis_monthly tier — the former
-- nightly analysis.pe_and_dividends / analysis_daily step 3 is gone):
-- analysis.pe / analysis.dividends / analysis.pe_ratio max(date) per
-- sec_type vs that sec_type's identity table
-- (stats.{etf,index,stock,industry}_identity — the SEC_TYPE_IDENTITY_TABLE
-- frontier the module's own detection uses). A lagging row means the
-- weekly PE / monthly dividends pass stopped for that sec_type.
-- Cadence: every pe:* row is WEEKLY now (the PE process is a weekly
-- task; pe:index / pe:industry are additionally weekly-SOURCED — the
-- CSIndex peg series — the only pe source those two have — merges
-- weekly via downloads.index.csindex.pe -> builds.index ->
-- builds.industry, and the pe-stage gate skips the stage until new
-- source pe lands), so all four carry a 10-calendar-day slack: under
-- the weekly cadence the lag stays under ~8-9 days even with the
-- publish lag + a weekend; beyond it the weekly chain genuinely
-- stopped. pe_ratio:* carry the same 10-day slack for ALL sec_types: a
-- ratio row needs BOTH legs' pe on the date, and the benchmark leg (the
-- SSE Composite — an index) is weekly-sourced itself, so every
-- sec_type's ratio frontier trails by the same weekly cadence; its
-- frontier is LEAST(sec_type's pe frontier, benchmark's pe frontier —
-- derived from the benchmark codes the ratio table itself names), i.e.
-- the check fires only when the ratio table stopped converging within
-- the benchmark lag it inherits by design.
-- dividends:* are MONTHLY (the dividends process is a monthly task), so
-- they carry a 35-calendar-day slack: under the monthly cadence (due at
-- the 1st, first trading night at/after) the lag stays under ~31 days
-- even with a holiday slide; beyond it the monthly chain genuinely
-- stopped.
-- Serves the analysis.pe_and_dividends item (DailyDataCheckJob,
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
   OR (t.code LIKE 'pe:%'
       AND t.latest_date < t.frontier_date - INTERVAL '10 days')
   OR (t.code LIKE 'pe_ratio:%'
       AND t.latest_date < t.frontier_date - INTERVAL '10 days')
   OR (t.code LIKE 'dividends:%'
       AND t.latest_date < t.frontier_date - INTERVAL '35 days')
