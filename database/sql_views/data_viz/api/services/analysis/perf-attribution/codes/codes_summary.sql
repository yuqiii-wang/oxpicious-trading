-- Perf-attr codes list ('summary' codeSource) — one row per subject code
-- with first/last date, n_dates and the benchmark list, read from the
-- stats.cross_stats_code_summary rollup (millisecond reads; the live
-- variant in codes_live.sql only covers the fresh-DB fallback). The latest
-- identity name is LEFT JOINed per code. The name rides a per-code
-- LATERAL top-1 probe driven by s.code (one index descent per output row)
-- — the former whole-universe `WITH latest_name AS (SELECT DISTINCT ON
-- (code) ...)` CTE walked the name table's FULL (code, date DESC) index
-- on every request regardless of how few codes s returns (report_F
-- pattern 3, 2026-12-09).
-- Serves GET /api/analysis/perf-attr/codes.
-- args:
--   sec_type: value text — cross_stats sec_type
--   name_table: fragment — PERF_ATTR_NAME_TABLE[sec_type] identity table
    SELECT
      s.code,
      COALESCE(n.name, '') AS name,
      s.first_date,
      s.last_date,
      s.n_dates,
      s.benchmarks
    FROM (
    SELECT
      cs.code,
      cs.first_date,
      cs.last_date,
      cs.n_dates,
      cs.benchmarks
    FROM stats.cross_stats_code_summary cs
    WHERE cs.sec_type = {{sec_type}}::text) s
    LEFT JOIN LATERAL (
          SELECT t.name
          FROM {{name_table}} t
          WHERE t.code = s.code
          ORDER BY t.date DESC
          LIMIT 1
        ) n ON true
    ORDER BY s.n_dates DESC NULLS LAST, s.code
