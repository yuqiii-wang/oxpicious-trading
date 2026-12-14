-- Volatility — display-name lookup from the sec_type's identity source
-- (latest identity row per code; the vol table carries no name). The
-- table is passed as a fragment arg (the pipeline is structured for
-- etf/index/stock). The variant list drives a per-code LATERAL top-1
-- probe (one index descent per code) — the former `DISTINCT ON (code)
-- ... ORDER BY code, date DESC` walked every bound code's FULL identity
-- history before keeping one row per code (report_F pattern 3,
-- 2026-12-09).
-- Serves GET /api/analysis/volatility/series
-- args:
--   codes: value text[] — codeVariants(target) (bare + suffixed forms)
--   identity_table: fragment — IDENTITY_TABLE[secType]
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
