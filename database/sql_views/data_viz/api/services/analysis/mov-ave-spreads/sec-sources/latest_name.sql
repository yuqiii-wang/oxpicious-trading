-- MA-Spread display-name lookup — the latest identity row across the
-- code's exchange-suffix variants, from the sec_type-appropriate identity
-- table. The variant list drives a per-code LATERAL top-1 probe (one
-- index descent per code; the wrapper then picks the overall-latest
-- variant's row) — the former `DISTINCT ON (code) ... ORDER BY code,
-- date DESC` walked every bound variant's FULL identity history before
-- keeping one row per code (report_F pattern 3, 2026-12-09). The naive
-- bare `ORDER BY date DESC LIMIT 1` form stays avoided either way: it
-- drove a date-index backward scan that filtered EVERY row of every
-- touched partition (~470k rows/partition, 4.4s measured 2026-09-29).
-- Serves GET /api/analysis/mov-ave-spread/chart/pairs (display name).
-- args:
--   codes: value text[] — the code variants to look up (codeVariants)
--   identity_table: fragment — SEC_SOURCES[sec_type].identityTable
    SELECT name
    FROM (
      SELECT l.code, l.name, l.date
      FROM (SELECT DISTINCT u.code FROM unnest({{codes}}::text[]) AS u(code)) d
      CROSS JOIN LATERAL (
            SELECT t.code, t.name, t.date
            FROM {{identity_table}} t
            WHERE t.code = d.code
            ORDER BY t.date DESC
            LIMIT 1
          ) l
    ) latest
    ORDER BY date DESC
    LIMIT 1
