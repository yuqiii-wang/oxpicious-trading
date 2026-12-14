-- SQL write action — analysis.holiday_events STALE-ROW PRUNE.
-- The events are re-derived whole from the published trading calendar
-- on every run and upserted by start_date; a closure the calendar no
-- longer derives (a corrected false-holiday entry, two closures merged
-- by a removed session) would otherwise linger and corrupt the session
-- context's to_start / from_start joins. Deletes the event rows whose
-- start_date is among the keys the fresh derivation does NOT carry.
-- Executed by analysis/holiday_study/store.py (HolidayStore
-- .write_calendar).
--
-- Params (asyncpg $n, in order):
--   $1 stale_starts DATE[] — start dates the calendar no longer derives
DELETE FROM analysis.holiday_events
WHERE start_date = ANY($1::date[])
