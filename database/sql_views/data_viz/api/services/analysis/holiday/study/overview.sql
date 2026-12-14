-- Holiday / weekend study — the page header's position read: the latest
-- session the slice holds, where it sits in the holiday calendar (the
-- weekday; the sessions through the next public-holiday event's eve and
-- since the previous one ended — weekends are not closures on that
-- axis, the session's weekday places it in the weekly cycle), and those
-- two events themselves (the next / previous holiday's class, festival
-- with a bridged event's last block, length). The calendar's coverage
-- frames the page.
-- Serves GET /api/analysis/holiday/overview
-- args:
--   sec_type: value smallint — LABEL_CODE.sec_type[sec_type]
--   scope: value smallint — LABEL_CODE.code_scope[scope]
--   next_kind_label: fragment — labelDecodeSql('holiday_kind', 'n.kind')
--   next_name_label: fragment — labelDecodeSql('holiday_name', 'n.name')
--   next_name_to_label: fragment — labelDecodeSql('holiday_name', 'n.name_to')
--   prev_kind_label: fragment — labelDecodeSql('holiday_kind', 'p.kind')
--   prev_name_label: fragment — labelDecodeSql('holiday_name', 'p.name')
--   prev_name_to_label: fragment — labelDecodeSql('holiday_name', 'p.name_to')
WITH latest AS (
    SELECT max(s.date) AS d
    FROM analysis.holiday_study_days s
    WHERE s.sec_type = {{sec_type}}
      AND s.scope = {{scope}}
)
SELECT h.coverage_start,
       h.coverage_end,
       l.d AS latest_session,
       d.weekday,
       d.to_offset,
       d.from_offset,
       n.start_date AS next_start,
       n.end_date AS next_end,
       n.kind AS next_kind,
       {{next_kind_label}} AS next_kind_label,
       n.name AS next_name,
       {{next_name_label}} AS next_name_label,
       n.name_to AS next_name_to,
       {{next_name_to_label}} AS next_name_to_label,
       n.calendar_days AS next_calendar_days,
       n.closed_sessions AS next_closed_sessions,
       n.blocks AS next_blocks,
       n.span_days AS next_span_days,
       n.next_session AS next_first_session_back,
       p.start_date AS prev_start,
       p.end_date AS prev_end,
       p.kind AS prev_kind,
       {{prev_kind_label}} AS prev_kind_label,
       p.name AS prev_name,
       {{prev_name_label}} AS prev_name_label,
       p.name_to AS prev_name_to,
       {{prev_name_to_label}} AS prev_name_to_label,
       p.calendar_days AS prev_calendar_days,
       p.closed_sessions AS prev_closed_sessions,
       p.blocks AS prev_blocks,
       p.span_days AS prev_span_days,
       p.next_session AS prev_first_session_back
FROM latest l
JOIN analysis.holiday_days d
  ON d.date = l.d
LEFT JOIN analysis.holiday_events n
  ON n.start_date = d.to_start
LEFT JOIN analysis.holiday_events p
  ON p.start_date = d.from_start
CROSS JOIN (
    SELECT min(date) AS coverage_start, max(date) AS coverage_end
    FROM analysis.holiday_days
) h
