-- Holiday / weekend study pipeline (analysis.holiday_study) — the
-- sessions the study table already holds for one (sec_type, scope): the
-- TARGET side of the incremental plan. Read on the table's primary key
-- columns (sec_type, scope, date).
-- Executed by analysis/holiday_study/store.py (HolidayStore
-- .study_sessions) on the run's write connection (own-target read).
-- args: sec_type: value smallint — SEC_TYPE_CODE[sec_type]
--       scope: value smallint — CODE_SCOPE_CODE[scope kind]
    SELECT d.date
    FROM analysis.holiday_study_days d
    WHERE d.sec_type = {{sec_type}}
      AND d.scope = {{scope}}
    ORDER BY d.date
