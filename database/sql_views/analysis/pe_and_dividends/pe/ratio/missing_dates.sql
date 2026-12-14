-- pe_ratio step (analysis.pe_and_dividends, pe/ratio.py) — the MISSING
-- ratio DATES of one sec_type's scope: dates where a scope code has a pe
-- row AND the benchmark has a pe row but analysis.pe_ratio has no
-- (sec_type, code, date) key. Returns DISTINCT dates (not keys — the
-- full-history backfill of an empty table would otherwise stream
-- millions of (code, date) tuples; a date-grain plan stays tiny and the
-- recompute of an already-written key on a flagged date is an idempotent
-- upsert). The benchmark intersection keeps UNFILLABLE dates out of the
-- plan — a pe day with no benchmark row yields no ratio row by
-- definition and would re-flag forever.
-- args:
--   sec_type: value int — the scope's sec_type label code
--   codes: value text[] — the run's frame codes (the active universe;
--     delisted codes are outside it and never count as missing — the
--     pe_pct detection contract)
--   bench_sec_type: value int — the benchmark's sec_type label code
--   bench_code: value text — the benchmark code
SELECT DISTINCT p.date
FROM analysis.pe p
LEFT JOIN analysis.pe_ratio r
    ON r.sec_type = p.sec_type AND r.code = p.code AND r.date = p.date
WHERE p.sec_type = {{sec_type}}
  AND p.code = ANY({{codes}}::text[])
  AND r.code IS NULL
  AND EXISTS (
      SELECT 1
      FROM analysis.pe b
      WHERE b.sec_type = {{bench_sec_type}}
        AND b.code = {{bench_code}}
        AND b.date = p.date
  )
