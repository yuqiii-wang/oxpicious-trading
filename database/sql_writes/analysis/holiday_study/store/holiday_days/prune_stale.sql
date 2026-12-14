-- SQL write action — analysis.holiday_days STALE-ROW PRUNE.
-- The session context is re-derived whole from the published trading
-- calendar on every run and upserted by date; a session the calendar no
-- longer holds (a special closure announced for a day the published
-- table called a session) would otherwise linger as a phantom session.
-- Deletes the rows whose date is among the keys the fresh derivation
-- does NOT carry.
-- Executed by analysis/holiday_study/store.py (HolidayStore
-- .write_calendar).
--
-- Params (asyncpg $n, in order):
--   $1 stale_dates DATE[] — sessions the calendar no longer holds
DELETE FROM analysis.holiday_days
WHERE date = ANY($1::date[])
