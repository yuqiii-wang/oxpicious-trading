-- Industry-attributions step — rolling-column repair detection: the
-- dates whose broad-market trading_amt rows SHOULD carry a rolling price
-- (benchmark_shared_weight > 0) but store a NULL one that a recompute can
-- actually FIX — typically after an ALTER TABLE ADD COLUMN or an
-- interrupted run. run_attributions re-derives exactly these dates in
-- place (repair mode).
--
-- The benchmark-close EXISTS excludes PERMANENT NULLs: when the
-- benchmark itself has no close on the row's date, the decomposition
-- legitimately leaves the rolling columns NULL and every recompute
-- re-inserts NULL. Counting those fired the old whole-table guard on
-- EVERY up-to-date run (2026-11-20 / 2026-11-24: 2 permanent rows at
-- 2021-04-06 for 399001 / 399006 truncated a healthy table twice).
-- args: none
    SELECT DISTINCT ia.date
    FROM analysis.industry_attributions ia
    WHERE ia.attribution_type = 'trading_amt'
      AND ia.benchmark_code IN (
          SELECT code FROM stats.sec_index_tags
          WHERE is_broad_market = TRUE
      )
      AND ia.benchmark_shared_weight > 0
      AND (
          ia.benchmark_non_this_industry_rolling_252days_price IS NULL
          OR ia.benchmark_non_this_industry_rolling_120days_price IS NULL
      )
      AND EXISTS (
          SELECT 1
          FROM stats.index_basic_stats ibs
          WHERE ibs.code = ia.benchmark_code
            AND ibs.date = ia.date
            AND ibs.close IS NOT NULL
      )
    ORDER BY ia.date
