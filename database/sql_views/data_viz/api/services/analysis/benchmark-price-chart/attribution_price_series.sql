-- Benchmark Attribution — the non-this-industry price columns + shared
-- weight for ONE (industry_id, benchmark_code) pair. Drives the green/red
-- shade overlay + the trading-amount bar highlight on the BenchmarkPriceChart;
-- the benchmark line itself is NOT part of this payload (the chart's 1st
-- plot fetches it once from /industry-attribution/benchmark-price — it was
-- duplicated per industry here until the 2026-12-12 trim).
-- Only the rolling_60days_price column is returned — the only window the UI
-- reads (the DB's other windows were consolidated away 2026-12-12).
-- attribution_type is pinned to 'trading_amt': the 'equal' rows duplicate the
-- same daily values (only industry_shared_weight differs), so without the
-- filter every date came back twice.
-- industry_label / benchmark_name / is_broad_market come from LATERAL
-- LIMIT-1 joins (no row multiplication).
-- Serves GET /api/analysis/industry-attribution/non-this-industry-price.
-- args:
--   industry_id: value text — the industry to price
--   benchmark_code: value text — the benchmark index code
SELECT
        ia.date,
        ia.benchmark_non_this_industry_rolling_60days_price     AS non_this_industry_rolling_60days_price,
        ia.benchmark_shared_weight,
        sc.industry_label,
        ii.name AS benchmark_name,
        sit.is_broad_market
     FROM analysis.industry_attributions ia
     LEFT JOIN LATERAL (
        SELECT industry_label
        FROM stats.sec_classification
        WHERE industry_id = ia.industry_id AND type = 'index'
          AND industry_label IS NOT NULL
        LIMIT 1
     ) sc ON true
     LEFT JOIN LATERAL (
        SELECT DISTINCT ON (code) code, name
        FROM stats.index_identity
        WHERE code = ia.benchmark_code
        ORDER BY code, date DESC
     ) ii ON true
     LEFT JOIN LATERAL (
        SELECT is_broad_market
        FROM stats.sec_index_tags
        WHERE code = ia.benchmark_code
        LIMIT 1
     ) sit ON true
     WHERE ia.industry_id = {{industry_id}}::text
       AND ia.benchmark_code = {{benchmark_code}}::text
       AND ia.attribution_type = 'trading_amt'
     ORDER BY ia.date ASC
