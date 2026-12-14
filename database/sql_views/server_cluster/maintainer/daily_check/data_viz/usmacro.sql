-- Daily data check — the UI's US macro source: the family frontier
-- (stats.us_macro_identity, "one row per US business day" — the UI
-- latest-dates probe reads its max(date)) AND, per leaf table, the
-- family's own recent sessions.
--
-- stats.us_macro_identity is the family's CALENDAR — one row per US
-- business day ANY US macro source touches (the union of the treasury,
-- index and short-rate dates). Its max(date) therefore says nothing
-- about each leaf — so:
--
--   code NULL        the family frontier — us_macro_identity max(date)
--                    vs the passage of time. The 5-calendar-day
--                    tolerance is the US weekend + T+1 publish slack
--                    (SOFR lands the next US morning); beyond it the
--                    builds.us_macro pipeline stopped.
--   code <leaf>      treasury | short_rate — the DAILY date-grain leaves
--                    each compared against the family's own US-weekday
--                    sessions of the last ~12, EXCLUDING the two
--                    newest (T+1 publish timing: SOFR for day D posts
--                    ~08:00 ET the next morning = ~21:00 Beijing, at or
--                    after the chain's 21:00 fire; the frontier date can also land
--                    IORB-only before its SOFR arrives the next pass —
--                    the build's frontier refresh re-visits it). A leaf
--                    row fires at 2+ missing sessions, not 1: the
--                    identity is the UNION of three calendars (bond
--                    publish days, equity days, fx days), so bond-CLOSED
--                    days the equity/fx side adds — Thanksgiving,
--                    Columbus Day — are sessions the curve legitimately
--                    never publishes (2026-11-26 Thanksgiving read as a
--                    1-session "hole" the first night this check
--                    shipped); a real downloader outage misses several.
--
-- Serves data_viz.usmacro (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per lagging table).
-- args: none
WITH family AS (
    SELECT MAX(date) AS frontier_date
    FROM stats.us_macro_identity
),
recent_sessions AS (
    SELECT DISTINCT i.date
    FROM stats.us_macro_identity i
    CROSS JOIN family f
    WHERE i.date >= f.frontier_date - INTERVAL '20 days'
      AND EXTRACT(ISODOW FROM i.date) <= 5
    ORDER BY i.date DESC
    LIMIT 12
),
sessions AS (
    -- drop the two NEWEST sessions: T+1 publish timing the next pass
    -- fills (DESC + OFFSET = skip the frontier pair)
    SELECT date FROM recent_sessions
    ORDER BY date DESC
    OFFSET 2
),
leaf_gaps AS (
    SELECT 'treasury'::text AS code,
           (SELECT MAX(date) FROM stats.us_treasury) AS latest_date,
           COUNT(*)::int AS missing_sessions,
           MIN(s.date) AS first_missing,
           MAX(s.date) AS last_missing
    FROM sessions s
    WHERE NOT EXISTS (
        SELECT 1 FROM stats.us_treasury t WHERE t.date = s.date)
    UNION ALL
    SELECT 'short_rate',
           (SELECT MAX(date) FROM stats.us_short_rate),
           COUNT(*)::int,
           MIN(s.date),
           MAX(s.date)
    FROM sessions s
    WHERE NOT EXISTS (
        SELECT 1 FROM stats.us_short_rate t WHERE t.date = s.date)
)
SELECT NULL::text AS code,
       (SELECT MAX(date) FROM stats.us_macro_identity) AS latest_date,
       f.frontier_date,
       NULL::int AS missing_sessions,
       NULL::date AS first_missing
FROM family f
WHERE (SELECT MAX(date) FROM stats.us_macro_identity) IS NULL
   OR (SELECT MAX(date) FROM stats.us_macro_identity) < CURRENT_DATE - INTERVAL '5 days'
UNION ALL
SELECT code,
       latest_date,
       last_missing AS frontier_date,
       missing_sessions,
       first_missing
FROM leaf_gaps
WHERE missing_sessions > 1
