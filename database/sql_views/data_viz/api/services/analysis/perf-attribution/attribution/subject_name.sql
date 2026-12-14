-- Perf-attr attribution — latest identity name for the subject code's
-- variants (first row wins; the service reads nameRows[0]). The variant
-- list drives a per-code LATERAL top-1 probe (one index descent per
-- code) — the former `DISTINCT ON (code) ... ORDER BY code, date DESC`
-- walked every bound variant's FULL identity history before keeping one
-- row per code (report_F pattern 3, 2026-12-09).
-- Serves GET /api/analysis/perf-attr/attribution.
-- args:
--   codes: value text[] — the subject's code variants (codeVariants)
--   name_table: fragment — PERF_ATTR_NAME_TABLE[sec_type] identity table
SELECT l.code, l.name
FROM (SELECT DISTINCT u.code FROM unnest({{codes}}::text[]) AS u(code)) d
CROSS JOIN LATERAL (
      SELECT t.code, t.name
      FROM {{name_table}} t
      WHERE t.code = d.code
      ORDER BY t.date DESC
      LIMIT 1
    ) l
ORDER BY l.code
