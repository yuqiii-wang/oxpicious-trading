-- Holiday / weekend study — one (sec_type, scope) slice's per-session
-- series: the cross-section's return / breadth / turnover readings with
-- each session's holiday position (the weekday, the next and previous
-- public-holiday event's class / festival / session offset, and whether
-- the session sits inside a bridged long-holiday span). The page's
-- timeline chart marks the closures off it.
-- Serves GET /api/analysis/holiday/sessions
-- args:
--   sec_type: value smallint — LABEL_CODE.sec_type[sec_type]
--   scope: value smallint — LABEL_CODE.code_scope[scope]
--   to_kind_label: fragment — labelDecodeSql('holiday_kind', 'd.to_kind')
--   to_name_label: fragment — labelDecodeSql('holiday_name', 'd.to_name')
--   from_kind_label: fragment — labelDecodeSql('holiday_kind', 'd.from_kind')
--   from_name_label: fragment — labelDecodeSql('holiday_name', 'd.from_name')
SELECT s.date,
       s.n_codes,
       s.median_ret::float8 AS median_ret,
       s.mean_ret::float8 AS mean_ret,
       s.trimmed_mean_ret::float8 AS trimmed_mean_ret,
       s.up_ratio::float8 AS up_ratio,
       s.down_ratio::float8 AS down_ratio,
       s.turnover::float8 AS turnover,
       s.amt_vs_ma20::float8 AS amt_vs_ma20,
       d.weekday,
       d.to_kind,
       {{to_kind_label}} AS to_kind_label,
       d.to_name,
       {{to_name_label}} AS to_name_label,
       d.to_offset,
       d.from_kind,
       {{from_kind_label}} AS from_kind_label,
       d.from_name,
       {{from_name_label}} AS from_name_label,
       d.from_offset,
       d.in_long_span
FROM analysis.holiday_study_days s
JOIN analysis.holiday_days d
  ON d.date = s.date
WHERE s.sec_type = {{sec_type}}
  AND s.scope = {{scope}}
ORDER BY s.date
