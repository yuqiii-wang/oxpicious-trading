-- SQL write action — analysis.holiday_study_days SCOPE PURGE.
-- The --force clear of one (sec_type, run scope) slice before the run
-- regenerates it (the table holds ~243 rows per year per scope — a
-- plain scoped DELETE, none of the code-keyed chunked machinery).
-- Executed by analysis/holiday_study/store.py (HolidayStore
-- .purge_study_scope).
--
-- Params (asyncpg $n, in order):
--   $1 sec_type  SMALLINT — static.label_dim 'sec_type' code
--   $2 scope     SMALLINT — static.label_dim 'code_scope' code
DELETE FROM analysis.holiday_study_days
WHERE sec_type = $1
  AND scope = $2
