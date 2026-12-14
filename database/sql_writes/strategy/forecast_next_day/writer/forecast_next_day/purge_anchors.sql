-- SQL write action — strategy.forecast_next_day ANCHOR purge (the
-- singleton run's forecast hook, 2026-12-14): drop exactly the run's
-- codes' CURRENT anchor rows before regenerating them, so a fired row a
-- previous pass registered beyond today's count cannot linger — while
-- the codes' EARLIER anchors (the forecast history the page's explicit
-- anchor lookups read) survive. The scope purge (purge_scope.sql) stays
-- the CLI's --force mode and is never the run hook's: the hook first
-- reused it and deleted a code's whole forecast history on one run.
-- Executed by strategy/forecast_next_day/fetch.py (ForecastFetch.purge_anchors).
-- Params (asyncpg $n, in order):
--   $1 sec_type SMALLINT (label code)
--   $2 codes    TEXT[]   the run's codes
--   $3 anchors  DATE[]   each code's anchor, positionally paired with codes
DELETE FROM strategy.forecast_next_day
WHERE sec_type = $1::smallint
  AND (code, anchor_date) IN (SELECT * FROM unnest($2::text[], $3::date[]))
