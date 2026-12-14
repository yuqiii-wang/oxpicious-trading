-- PE & Dividend valuation — latest-name lookup for one code (all variants)
-- from the sec_type's identity table (first row wins; callers read
-- nameRows[0]). Shared by the chart and streaks fetches. The variant
-- list drives a per-code LATERAL top-1 probe (one index descent per
-- code) — the former `DISTINCT ON (code) ... ORDER BY code, date DESC`
-- walked every bound variant's FULL identity history before keeping one
-- row per code (report_F pattern 3, 2026-12-09).
-- Serves GET /api/analysis/pe/chart, /api/analysis/pe/streaks.
-- args:
--   codes: value text[] — the code's variants (codeVariants)
--   identity_table: fragment — SEC_SOURCES[sec_type].identityTable
    SELECT l.code, l.name
    FROM (SELECT DISTINCT u.code FROM unnest({{codes}}::text[]) AS u(code)) d
    CROSS JOIN LATERAL (
          SELECT t.code, t.name
          FROM {{identity_table}} t
          WHERE t.code = d.code
          ORDER BY t.date DESC
          LIMIT 1
        ) l
    ORDER BY l.code
