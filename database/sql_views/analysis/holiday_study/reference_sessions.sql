-- Holiday / weekend study pipeline (analysis.holiday_study) — the real
-- A-share sessions as the STOCK bars table recorded them, inside the
-- published trading calendar's coverage: the reference the run-time
-- calendar audit compares the calendar against (a session in the data
-- but not in the calendar = a closure the calendar lacks; a calendar
-- session with no data = a hole or a false holiday). The whole stock
-- universe's dates — never one code's.
-- Executed by analysis/holiday_study/fetch.py (HolidayStudySources
-- .fetch_reference_sessions).
-- args: lo: value date — the calendar coverage start
--       hi: value date — the calendar coverage end
    SELECT DISTINCT s.date
    FROM stats.stock_basic_stats s
    WHERE s.date >= {{lo}}::date
      AND s.date <= {{hi}}::date
    ORDER BY s.date
