-- Daily data check — analysis_daily step 6 (analysis.options):
-- analysis.options_spot_daily table-wide max(date) vs the
-- stats.options_terms x stats.options_settlement frontier (the
-- fetch_missing_spot_dates source the module itself uses — table-wide
-- here; the per-pair module gate for non-analyzable products stays OUT
-- of this check so a gated product never false-alarms). 1-day slack
-- for the settlement files' late-afternoon publish; beyond it the
-- nightly options pass stopped. (The expiry-keyed family tables ride
-- the same nightly run — the spot table is their canary.)
-- The 2026-12-09 guide tables (options_vol_index_stats,
-- options_strike_oi_gex, options_wall_gex_stats — date-keyed, written
-- by the SAME sequential pass as the spot table) ride the same
-- frontier test under their own row keys (the table name as the code
-- label): they move in lockstep with the spot table, so a lag here
-- means the pass stopped after the spot step. An EMPTY table
-- (latest_date IS NULL) reads as lagging from its first session on.
-- Serves analysis.options (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- table-wide row per lagging table, the spot canary under a NULL code).
-- args: none
WITH frontier AS (
    SELECT MAX(t.date) AS frontier_date
    FROM stats.options_terms t
    JOIN stats.options_settlement s
      ON s.date = t.date AND s.contract_code = t.contract_code
),
built AS (
    SELECT NULL::text AS label, MAX(date) AS latest_date
    FROM analysis.options_spot_daily
    UNION ALL
    SELECT 'options_vol_index_stats', MAX(date)
    FROM analysis.options_vol_index_stats
    UNION ALL
    SELECT 'options_strike_oi_gex', MAX(date)
    FROM analysis.options_strike_oi_gex
    UNION ALL
    SELECT 'options_wall_gex_stats', MAX(date)
    FROM analysis.options_wall_gex_stats
)
SELECT b.label AS code, b.latest_date, f.frontier_date
FROM frontier f CROSS JOIN built b
WHERE b.latest_date IS NULL
   OR b.latest_date < f.frontier_date - INTERVAL '1 day'
