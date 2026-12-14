-- Market crowdedness — latest display name per member stock (stats.
-- stock_identity) for the top_stocks tooltip evidence (the name falls
-- back to the code caller-side). The member list drives a per-code
-- LATERAL top-1 probe (one PK (code, date) descent per code) — the
-- former `DISTINCT ON (code) ... ORDER BY code, date DESC` walked the
-- (code, date DESC) index of ALL 16 partitions for every bound code's
-- full history (7.66M rows traversed for ~3.5k codes, 15.8s measured
-- 2026-12-09; report_F pattern 3).
-- args:
--   stock_codes: value text[] — the sorted member stock codes
    SELECT l.code AS stock_code, l.name
    FROM (SELECT DISTINCT u.code FROM unnest({{stock_codes}}::text[]) AS u(code)) d
    CROSS JOIN LATERAL (
          SELECT si.code, si.name
          FROM stats.stock_identity si
          WHERE si.code = d.code
          ORDER BY si.date DESC
          LIMIT 1
        ) l
    ORDER BY l.code
