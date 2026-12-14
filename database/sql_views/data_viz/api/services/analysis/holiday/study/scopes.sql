-- Holiday / weekend study — the (sec_type, scope) slices the study
-- table holds (one row per slice the weekly analysis.holiday_study run
-- populated: the full index universe, the important stocks …) with
-- their session count and span. Drives the Commons Holiday page's
-- scope toggle.
-- Serves GET /api/analysis/holiday/scopes
-- args:
--   sec_type_label: fragment — labelDecodeSql('sec_type', 's.sec_type')
--   scope_label: fragment — labelDecodeSql('code_scope', 's.scope')
    SELECT s.sec_type,
           {{sec_type_label}} AS sec_type_label,
           s.scope,
           {{scope_label}} AS scope_label,
           count(*)::int AS n_sessions,
           min(s.date) AS first_date,
           max(s.date) AS last_date
    FROM analysis.holiday_study_days s
    GROUP BY s.sec_type, s.scope
    ORDER BY s.sec_type, s.scope
