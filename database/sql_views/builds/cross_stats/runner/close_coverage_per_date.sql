-- Close coverage per date — the target-date completeness gate's data
-- (CrossStatsRunner._gate_target_dates): for each date of the reference
-- window, and for each candidate date, how many index codes hold a
-- non-NULL close in stats.index_basic_stats, and how many of those are
-- broad-market benchmarks (sec_classification sector_id='BROAD', type
-- 'index', active — the benchmark pool fetch_index_closes keeps).
--
-- Why: the SSE/SZSE EOD lands the same evening but the CSIndex EOD only
-- the next day, so an evening run sees roughly half the codes. A date in
-- the window is complete when its count is close to the window maximum
-- (config.DATE_CLOSE_QUORUM_PCT). A date with no broad close can never
-- yield pair rows (holiday placeholder) whatever its age. Candidates older
-- than the window are listed by the ANY(...) arm so an old date
-- unregistered for a rebuild is not read as "no closes" (it is not judged
-- against the maximum — the index universe then was a different one).
-- Serves builds.cross_stats runner step 1 (incremental target-date gate).
-- args:
--   since: value date — reference window start (inclusive)
--   dates: value date[] — the candidate dates (may lie before the window)
SELECT b.date,
       count(*)::int AS n_close,
       count(*) FILTER (WHERE broad.code IS NOT NULL)::int AS n_broad_close
FROM stats.index_basic_stats b
LEFT JOIN (
    -- DISTINCT: one row per broad code, so the join never multiplies a
    -- close (a code can carry several classification rows).
    SELECT DISTINCT code
    FROM stats.sec_classification
    WHERE sector_id = 'BROAD' AND type = 'index' AND is_active = TRUE
) broad ON broad.code = b.code
WHERE b.close IS NOT NULL
  AND (b.date >= {{since}}::date OR b.date = ANY({{dates}}::date[]))
GROUP BY b.date
ORDER BY b.date
