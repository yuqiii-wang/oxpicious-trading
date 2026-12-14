-- pe_ratio step (analysis.pe_and_dividends, pe/ratio.py) — the BENCHMARK
-- series: the benchmark code's own RAW pe from analysis.pe (strictly
-- positive by clean_pe construction — invalid values have no row), one
-- row per date. Small (~1.7k rows) — fetched once per pe_ratio run; the
-- in-memory pe_ratio compute merges the run's detail frame against it.
-- args:
--   sec_type: value int — the benchmark's sec_type label code
--   code: value text — the benchmark code
SELECT extract(epoch from date)::float8 AS date,
       pe::float8 AS bench_pe
FROM analysis.pe
WHERE sec_type = {{sec_type}}
  AND code = {{code}}
ORDER BY date ASC
