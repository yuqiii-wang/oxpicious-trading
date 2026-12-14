-- Daily data check — the UI's debt source: the family frontier
-- (stats.debt_calendar, "one row per trading day" — the UI latest-dates
-- probe reads its max(date), see data_viz/api/services/cache/
-- latest_dates) AND, per leaf table, the family's own recent sessions.
--
-- stats.debt_calendar is the family's CALENDAR — one row per published
-- session of ANY debt source — and the sources advance it on their own
-- clocks (ChinaBond's evening curve, the 11:00 SHIBOR fixing, the 11:30
-- repo fixings, the PBoC's ~09:00 bulletins; LPR monthly). Its max(date)
-- therefore says nothing about each leaf: on 2026-11-28 the calendar
-- (then the date-only debt_identity), the
-- treasury curve and the repo fixings held 2026-11-27 while
-- stats.debt_shibor stopped at 11-26 (its chunk was fetched before the
-- fixing existed), and this calendar-only check read "loaded". So:
--
--   code NULL   the family frontier — stats.debt_calendar max(date) vs
--               the index bars frontier. The 4-calendar-day tolerance is
--               the publish-lag slack; beyond it the builds/bond pipeline
--               stopped (the original row, unchanged).
--   code <leaf> shibor | repo_fixing | treasury | credit_curve | cds — the
--               DAILY leaves each compared against the family's own
--               sessions of the last 10 days. A leaf that lacks one has a
--               hole the build's per-table scope (builds/bond/incremental
--               .py) or its download failed to fill; latest_date is the
--               leaf's max(date), frontier_date the newest session it
--               lacks, missing_sessions / first_missing the shape of the
--               gap. (cds = the long-grain CFETS-SHCH CDS index family,
--               2026-12-04 — a date it holds any (index, tenor) quote for
--               counts as held.)
--
-- Two exclusions keep the per-leaf rows signal, not noise:
--   * the family's NEWEST session is left out — a leaf that merely lacks
--     it is publish timing the next chain fills (ChinaBond's curves post in the
--     evening around the chain fire; the SHIBOR / fixing downloaders'
--     content gate refetches on the nightly pass), and the arrangement pre-check already queues
--     that re-run. A session still missing once a newer one exists is a
--     hole (the 2026-11-27 SHIBOR gap was exactly this: the frontier on
--     Saturday, an older session by Monday);
--   * weekends — the year-end valuation days (2022-12-31, 2023-12-31) only
--     ChinaBond publishes are sessions no fixing owes.
--
-- Serves data_viz.debt (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per lagging table).
-- args: none
WITH index_frontier AS (
    SELECT MAX(date) AS frontier_date
    FROM stats.index_basic_stats
    WHERE close IS NOT NULL
),
family AS (
    SELECT MAX(date) AS frontier_date
    FROM stats.debt_calendar
),
sessions AS (
    SELECT DISTINCT i.date
    FROM stats.debt_calendar i
    CROSS JOIN family f
    WHERE i.date >= f.frontier_date - INTERVAL '10 days'
      AND i.date < f.frontier_date
      AND EXTRACT(ISODOW FROM i.date) <= 5
),
leaf_gaps AS (
    SELECT 'shibor'::text AS code,
           (SELECT MAX(date) FROM stats.debt_shibor) AS latest_date,
           COUNT(*)::int AS missing_sessions,
           MIN(s.date) AS first_missing,
           MAX(s.date) AS last_missing
    FROM sessions s
    WHERE NOT EXISTS (
        SELECT 1 FROM stats.debt_shibor t WHERE t.date = s.date)
    UNION ALL
    SELECT 'repo_fixing',
           (SELECT MAX(date) FROM stats.debt_repo_fixing),
           COUNT(*)::int,
           MIN(s.date),
           MAX(s.date)
    FROM sessions s
    WHERE NOT EXISTS (
        SELECT 1 FROM stats.debt_repo_fixing t WHERE t.date = s.date)
    UNION ALL
    SELECT 'treasury',
           (SELECT MAX(date) FROM stats.debt_treasury),
           COUNT(*)::int,
           MIN(s.date),
           MAX(s.date)
    FROM sessions s
    WHERE NOT EXISTS (
        SELECT 1 FROM stats.debt_treasury t WHERE t.date = s.date)
    UNION ALL
    SELECT 'credit_curve',
           (SELECT MAX(date) FROM stats.debt_credit_curve),
           COUNT(*)::int,
           MIN(s.date),
           MAX(s.date)
    FROM sessions s
    WHERE NOT EXISTS (
        SELECT 1 FROM stats.debt_credit_curve t WHERE t.date = s.date)
    UNION ALL
    SELECT 'cds',
           (SELECT MAX(date) FROM stats.debt_cds),
           COUNT(*)::int,
           MIN(s.date),
           MAX(s.date)
    FROM sessions s
    WHERE NOT EXISTS (
        SELECT 1 FROM stats.debt_cds t WHERE t.date = s.date)
)
SELECT NULL::text AS code,
       (SELECT MAX(date) FROM stats.debt_calendar) AS latest_date,
       f.frontier_date,
       NULL::int AS missing_sessions,
       NULL::date AS first_missing
FROM family f
WHERE (SELECT MAX(date) FROM stats.debt_calendar) IS NULL
   OR (SELECT MAX(date) FROM stats.debt_calendar) <
      (SELECT frontier_date FROM index_frontier) - INTERVAL '4 days'
UNION ALL
SELECT code,
       latest_date,
       last_missing AS frontier_date,
       missing_sessions,
       first_missing
FROM leaf_gaps
WHERE missing_sessions > 0
