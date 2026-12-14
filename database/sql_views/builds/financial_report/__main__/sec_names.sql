-- {code: short name} of every security for the build's is_self detection
-- (a security's own name printed as one of its holders): one row per
-- code, the primary parent-index row first where a code is listed under
-- several. No args. Kept as the whole-relation DISTINCT ON (2026-12-09
-- audit re-check): the per-code LATERAL pick measured 43.6ms vs 9.1ms
-- here — the driver would re-probe the (code, parent_index_code) PK once
-- per output code (~14k probes) where the one-pass sort of the 17.5k-row
-- classification is cheaper; the audit's slow name-not-null census
-- (report_F pattern 3, e661255d) matched no production caller and is not
-- this table.
SELECT DISTINCT ON (code) code, name
  FROM stats.sec_classification
 WHERE type IN ('etf', 'stock') AND name IS NOT NULL
 ORDER BY code, parent_index_is_primary DESC
