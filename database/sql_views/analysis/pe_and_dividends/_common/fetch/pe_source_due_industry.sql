-- pe-stage weekly gate — INDUSTRY leg (analysis.pe_and_dividends).
--
-- Same gate as pe_source_due_index (see that file): the industry pe
-- source is stats.industry_basic_stats.mean_pe — the cross-sectional AVG
-- of member-index raw PE — which only gains values after the weekly
-- CSIndex peg merge has flowed through builds.index -> builds.industry.
-- The probe mirrors the stage's own source exactly: pool 'all'
-- (pool_size = 3, the fetch_industry_pe_and_close slice). COALESCE down
-- to a pre-history floor so an empty analysis.pe (first run) is always
-- due.
-- args: none
SELECT EXISTS (
    SELECT 1
    FROM stats.industry_basic_stats ib
    WHERE ib.pool_size = 3
      AND ib.aggregation_src = 3
      AND ib.mean_pe IS NOT NULL
      AND ib.date > COALESCE(
          (SELECT MAX(date) FROM analysis.pe WHERE sec_type = 3),
          '1900-01-01'::date)
) AS due
