-- PE ratio vs benchmark — one asset's daily PE-ratio series
-- (analysis.pe_ratio) drawn against the benchmark's own daily PE series
-- (analysis.pe, the benchmark sec_type + code), so the UI can plot the
-- ratio and the benchmark level side by side over one shared date axis.
-- Drives from the benchmark's dates (the ratio's rows can only exist
-- there) and LEFT JOINs the ratio table — one row per benchmark date,
-- NULL pe_ratio where the security has no ratio that day (no pe leg /
-- benchmark-free day). Rendered by getPeRatio
-- (data_viz/api/services/analysis/pe/ratio.ts).
-- Serves GET /api/analysis/pe/ratio.
-- args:
--   codes: value text[] — the code's variants (codeVariants)
--   sec_type: value int — the request's sec_type label code (the
--     ratio table's PK grain — codes can collide across sec_types)
--   benchmark_sec_type: value int — the benchmark's sec_type label code
--   benchmark_code: value text — the benchmark code (the ratio table's
--     own benchmark_code column value)
WITH bench AS (
    SELECT date, pe
    FROM analysis.pe
    WHERE sec_type = {{benchmark_sec_type}}
      AND code = {{benchmark_code}}
)
SELECT
    b.date,
    b.pe AS benchmark_pe,
    r.pe_ratio
FROM bench b
LEFT JOIN analysis.pe_ratio r
    ON r.benchmark_code = {{benchmark_code}}
   AND r.sec_type = {{sec_type}}
   AND r.code = ANY({{codes}}::text[])
   AND r.date = b.date
ORDER BY b.date ASC
