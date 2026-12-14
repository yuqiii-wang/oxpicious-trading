-- Holiday / weekend study pipeline (analysis.holiday_study) — the run
-- scope's own sessions: every date at least one scoped code carries a
-- bar for. The SOURCE side of the incremental plan (the candidate
-- sessions are these minus the target's, plus the newest-session
-- refresh window); the pipeline keeps only the dates the published
-- trading calendar holds as sessions (an index-scope read also carries
-- the overseas indices' off-calendar dates).
-- Executed by analysis/holiday_study/fetch.py (HolidayStudySources
-- .fetch_source_sessions).
-- args: bars_table: fragment — SEC_TYPE_SOURCES[sec_type].bars_table
--       codes: value text[] — the run's code scope
    SELECT DISTINCT s.date
    FROM {{bars_table}} s
    WHERE s.code = ANY({{codes}}::text[])
    ORDER BY s.date
