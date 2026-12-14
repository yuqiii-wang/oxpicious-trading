"""Holiday / weekend study — how the A-share market trades around its
closures (analysis.holiday_study).

The studied hypothesis (user-directed 2026-12-13): facing a coming
weekend or holiday some investors sell to step away from the holiday
risk, and individuals cash out positions to spend — so the sessions
before a closure are weak / thin and the sessions after it recover.
Closures are categorized as WEEKEND / SHORT HOLIDAY / LONG HOLIDAY
(:mod:`analysis.holiday_study.calendar`); the pipeline writes three
tables:

  analysis.holiday_events     every market closure with its class
  analysis.holiday_days       each session's position in the calendar
  analysis.holiday_study_days the cross-section of a run scope per
                              session (return + turnover gauges)

and the UI's sql views aggregate the last by the session's position
into the closure profiles. Run via ``python -m analysis.holiday_study``.
"""
