-- Holiday / weekend study — every public-holiday EVENT with the run
-- scope's measured windows around it: the N sessions before it (N = the
-- window arg, 5 on the page — their summed cross-sectional median
-- return, pre5, and trimmed mean, the eve's own median return, the
-- average share of codes down and the average turnover gap) and the N
-- after (post5, the first session back's return, the same breadth /
-- turnover readings). The windows are the TRUE N sessions on each side
-- of the event's eve / first session back: holiday_days' to_offset /
-- from_offset count sessions through the NEXT public holiday's eve and
-- since the PREVIOUS one ended — weekends are not closures on that
-- axis (they are a class of their own, measured in the profile), so an
-- intervening weekend inside the run-up does not cut the window. A
-- bridged event (blocks > 1) is one row: its pre-window runs to its
-- FIRST block's eve, its post-window starts after its LAST block; the
-- sessions between the blocks are left out. n_pre / n_post count the
-- sessions each window actually holds (5 = complete; NULL = the data has
-- not reached that window yet — an event before the first session, or
-- still more than N sessions ahead).
-- Serves GET /api/analysis/holiday/events
-- args:
--   sec_type: value smallint — LABEL_CODE.sec_type[sec_type]
--   scope: value smallint — LABEL_CODE.code_scope[scope]
--   window: value int — sessions on each side of the event measured
--   weekend_code: value smallint — LABEL_CODE.holiday_kind.weekend (excluded)
--   kind_label: fragment — labelDecodeSql('holiday_kind', 'e.kind')
--   name_label: fragment — labelDecodeSql('holiday_name', 'e.name')
--   name_to_label: fragment — labelDecodeSql('holiday_name', 'e.name_to')
WITH pre AS (
    SELECT d.to_start,
           count(*)::int AS n_pre,
           sum(s.median_ret)::float8 AS pre5_ret,
           sum(s.trimmed_mean_ret)::float8 AS pre5_trimmed,
           (array_agg(s.median_ret ORDER BY d.to_offset))[1]::float8 AS eve_ret,
           avg(s.down_ratio)::float8 AS pre_down,
           avg(s.amt_vs_ma20)::float8 AS pre_amt
    FROM analysis.holiday_days d
    JOIN analysis.holiday_study_days s
      ON s.date = d.date
    WHERE s.sec_type = {{sec_type}}
      AND s.scope = {{scope}}
      AND d.to_offset <= {{window}}
      AND NOT d.in_long_span
    GROUP BY d.to_start
),
post AS (
    SELECT d.from_start,
           count(*)::int AS n_post,
           sum(s.median_ret)::float8 AS post5_ret,
           sum(s.trimmed_mean_ret)::float8 AS post5_trimmed,
           (array_agg(s.median_ret ORDER BY d.from_offset))[1]::float8 AS post1_ret,
           avg(s.down_ratio)::float8 AS post_down,
           avg(s.amt_vs_ma20)::float8 AS post_amt
    FROM analysis.holiday_days d
    JOIN analysis.holiday_study_days s
      ON s.date = d.date
    WHERE s.sec_type = {{sec_type}}
      AND s.scope = {{scope}}
      AND d.from_offset <= {{window}}
      AND NOT d.in_long_span
    GROUP BY d.from_start
)
SELECT e.start_date,
       e.end_date,
       e.kind,
       {{kind_label}} AS kind_label,
       e.name,
       {{name_label}} AS name_label,
       e.name_to,
       {{name_to_label}} AS name_to_label,
       e.calendar_days,
       e.closed_sessions,
       e.blocks,
       e.span_days,
       e.prev_session,
       e.next_session,
       pre.n_pre,
       pre.pre5_ret,
       pre.pre5_trimmed,
       pre.eve_ret,
       pre.pre_down,
       pre.pre_amt,
       post.n_post,
       post.post5_ret,
       post.post5_trimmed,
       post.post1_ret,
       post.post_down,
       post.post_amt
FROM analysis.holiday_events e
LEFT JOIN pre
  ON pre.to_start = e.start_date
LEFT JOIN post
  ON post.from_start = e.start_date
WHERE e.kind <> {{weekend_code}}
ORDER BY e.start_date
