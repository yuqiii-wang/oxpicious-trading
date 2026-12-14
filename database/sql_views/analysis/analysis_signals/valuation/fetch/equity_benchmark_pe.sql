-- Valuation pipeline (analysis/valuation) — the DEBT-side reverse
-- premium's EQUITY leg (valuation type 5 bond_equity_premium, 债股性价比,
-- 2026-12-07): the benchmark code's PE by date from analysis.pe (sec_type
-- index) — config ERP_EQUITY_BENCHMARK_CODE = the SSE Composite 000001,
-- the pe_ratio stage's benchmark (the constant is passed, never inline).
-- The debt step merges it onto the yield registry by date (inner: a row
-- exists where both the yield and the benchmark PE publish) and computes
-- yield − 100/pe in bp.
-- args:
--   sec_type: value smallint — static.label_dim 'sec_type' code (index)
--   code:     value text — the benchmark code (ERP_EQUITY_BENCHMARK_CODE)
    SELECT extract(epoch from p.date)::float8 AS date_epoch,
           p.pe::float8                       AS pe
    FROM analysis.pe p
    WHERE p.sec_type = {{sec_type}}::smallint
      AND p.code = {{code}}::text
      AND p.pe IS NOT NULL
    ORDER BY p.date
