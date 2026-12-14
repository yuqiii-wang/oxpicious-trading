-- Stage completeness — downloads/stock_daily: the stock bars' frontier
-- session vs the PREVIOUS session's coverage (the family_coverage /
-- daily_check stock_daily convention). Zero rows = complete; the gap
-- rows the StageCompletenessReader classifies by gap_code IS NULL:
-- (1) MISSING DATE — the expected session has NO bars at all (one row,
--     gap_code NULL);
-- (2) MISSING CODES — the session's loaded-code count is under 0.9 of
--     the previous session's (the partial-load shape; the staggered
--     bar arrival — about 310 of 7000 stock codes land their newest bar
--     a day late — stays under this ratio and must not alarm), one row
--     per previous-session code absent from the session.
-- NEVER stats.index_identity as the reference: the intraday stream
-- pollers pre-seed it during the live session (pre_check.py L32).
-- Served by server_cluster/maintainer/stage_completeness.py
-- (StageCompletenessReader — the StageGate data phase + GET /stage-
-- completeness).
-- args:
--   session: value date — the expected session (expected_publish_session)
--   prev:    value date — the session before it
WITH covered AS (
    SELECT COUNT(DISTINCT code) AS n
    FROM stats.stock_basic_stats
    WHERE close IS NOT NULL
      AND date = {{session}}::date
),
expected AS (
    SELECT COUNT(DISTINCT code) AS n
    FROM stats.stock_basic_stats
    WHERE close IS NOT NULL
      AND date = {{prev}}::date
)
SELECT {{session}}::date AS gap_date,
       NULL::text AS gap_code,
       'no bars for the expected session' AS detail
 WHERE (SELECT n FROM covered) = 0
UNION ALL
SELECT {{session}}::date AS gap_date,
       p.code::text AS gap_code,
       'present ' || {{prev}}::text || ', absent ' || {{session}}::text AS detail
  FROM (
        SELECT DISTINCT b.code
          FROM stats.stock_basic_stats b
         WHERE b.close IS NOT NULL
           AND b.date = {{prev}}::date
       ) p
 WHERE (SELECT n FROM covered) > 0
   AND (SELECT n FROM covered) < (SELECT n FROM expected) * 0.9
   AND NOT EXISTS (
        SELECT 1 FROM stats.stock_basic_stats b2
         WHERE b2.close IS NOT NULL
           AND b2.date = {{session}}::date
           AND b2.code = p.code)
