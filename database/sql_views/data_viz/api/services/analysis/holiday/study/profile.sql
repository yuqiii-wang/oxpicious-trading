-- Holiday / weekend study — the CLOSURE PROFILES: for each closure class
-- (weekend / short_holiday / long_holiday), each side (the sessions
-- BEFORE it — offset 1 = the eve — and AFTER it — offset 1 = the first
-- session back) and each session offset, how the run scope's
-- cross-section behaved: the median / mean / spread of the
-- cross-sectional median return, its win rate, the share of codes up /
-- down, and the turnover gap to the prior-20-session mean (its median
-- and mean, and how often the session traded THINNER than that mean).
-- Robust statistics on purpose — single events are outlier-driven
-- (the 2020 春节 COVID crash, the 2024-09-30 stimulus rally).
-- codes_median is each bucket's cross-section size (how many of the
-- scope's codes carried a return on a typical session of the bucket) —
-- a scope's coverage grows over time (the important stocks' history
-- before 2026 is ~110 codes, 355 since), so it is shown beside every
-- figure.
--
-- The weekend is periodic, so it rides the weekday (T-1 = Friday ..
-- T-4 = Tuesday; T+1 = Monday .. T+4 = Thursday — a fifth session would
-- be the other side's first) and only counts sessions at least
-- 'weekend_dist' sessions clear of any public holiday, so a holiday's
-- run-up does not leak into the weekend baseline. Holiday offsets are
-- sessions through the event's eve / since it ended (a bridged
-- long-holiday event is ONE event: before its first block, after its
-- last; the sessions between its blocks are left out).
-- Serves GET /api/analysis/holiday/profile
-- args:
--   sec_type: value smallint — LABEL_CODE.sec_type[sec_type]
--   scope: value smallint — LABEL_CODE.code_scope[scope]
--   window: value int — the farthest session offset kept
--   weekend_code: value smallint — LABEL_CODE.holiday_kind.weekend
--   short_code: value smallint — LABEL_CODE.holiday_kind.short_holiday
--   long_code: value smallint — LABEL_CODE.holiday_kind.long_holiday
--   weekend_dist: value int — sessions a weekend-baseline session must lie from any public holiday
--   weekend_kind_label: fragment — labelDecodeSql('holiday_kind', the weekend code literal)
--   to_kind_label: fragment — labelDecodeSql('holiday_kind', 'b.to_kind')
--   from_kind_label: fragment — labelDecodeSql('holiday_kind', 'b.from_kind')
WITH base AS (
    SELECT s.n_codes, s.median_ret, s.mean_ret, s.trimmed_mean_ret,
           s.up_ratio, s.down_ratio, s.amt_vs_ma20,
           d.weekday, d.to_kind, d.to_offset, d.from_kind, d.from_offset,
           d.in_long_span
    FROM analysis.holiday_study_days s
    -- the 5y lookback cap (2026-12-15): the cross-session medians and
    -- hit rates pool the study's trailing 5y (was the whole history)
    JOIN analysis.holiday_days d
      ON d.date = s.date
    WHERE s.sec_type = {{sec_type}}
      AND s.date >= (SELECT max(s2.date) - interval '5 years'
                     FROM analysis.holiday_study_days s2
                     WHERE s2.sec_type = {{sec_type}})
      AND s.scope = {{scope}}
), cells AS (
    SELECT {{weekend_code}}::smallint AS kind,
           {{weekend_kind_label}} AS kind_label,
           'pre'::text AS side,
           5 - b.weekday AS offset,
           b.n_codes, b.median_ret, b.mean_ret, b.trimmed_mean_ret, b.up_ratio,
           b.down_ratio, b.amt_vs_ma20
    FROM base b
    WHERE NOT b.in_long_span
      AND b.weekday BETWEEN 1 AND 4
      AND (b.to_offset IS NULL OR b.to_offset > {{weekend_dist}})
      AND (b.from_offset IS NULL OR b.from_offset > {{weekend_dist}})
    UNION ALL
    SELECT {{weekend_code}}::smallint AS kind,
           {{weekend_kind_label}} AS kind_label,
           'post'::text AS side,
           b.weekday + 1 AS offset,
           b.n_codes, b.median_ret, b.mean_ret, b.trimmed_mean_ret, b.up_ratio,
           b.down_ratio, b.amt_vs_ma20
    FROM base b
    WHERE NOT b.in_long_span
      AND b.weekday BETWEEN 0 AND 3
      AND (b.to_offset IS NULL OR b.to_offset > {{weekend_dist}})
      AND (b.from_offset IS NULL OR b.from_offset > {{weekend_dist}})
    UNION ALL
    SELECT b.to_kind AS kind,
           {{to_kind_label}} AS kind_label,
           'pre'::text AS side,
           b.to_offset AS offset,
           b.n_codes, b.median_ret, b.mean_ret, b.trimmed_mean_ret, b.up_ratio,
           b.down_ratio, b.amt_vs_ma20
    FROM base b
    WHERE NOT b.in_long_span
      AND b.to_kind IN ({{short_code}}, {{long_code}})
      AND b.to_offset <= {{window}}
    UNION ALL
    SELECT b.from_kind AS kind,
           {{from_kind_label}} AS kind_label,
           'post'::text AS side,
           b.from_offset AS offset,
           b.n_codes, b.median_ret, b.mean_ret, b.trimmed_mean_ret, b.up_ratio,
           b.down_ratio, b.amt_vs_ma20
    FROM base b
    WHERE NOT b.in_long_span
      AND b.from_kind IN ({{short_code}}, {{long_code}})
      AND b.from_offset <= {{window}}
)
SELECT c.kind,
       c.kind_label,
       c.side,
       c.offset,
       count(*)::int AS n_sessions,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY c.n_codes)::float8 AS codes_median,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY c.median_ret)::float8 AS ret_median,
       avg(c.median_ret)::float8 AS ret_mean,
       stddev_samp(c.median_ret)::float8 AS ret_std,
       avg((c.median_ret > 0)::int)::float8 AS ret_up_rate,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY c.trimmed_mean_ret)::float8 AS trimmed_median,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY c.mean_ret)::float8 AS mean_ret_median,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY c.up_ratio)::float8 AS up_ratio_median,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY c.down_ratio)::float8 AS down_ratio_median,
       count(c.amt_vs_ma20)::int AS n_amt,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY c.amt_vs_ma20)::float8 AS amt_vs_ma20_median,
       avg(c.amt_vs_ma20)::float8 AS amt_vs_ma20_mean,
       avg((c.amt_vs_ma20 < 0)::int)::float8 AS amt_thin_rate
FROM cells c
GROUP BY c.kind, c.kind_label, c.side, c.offset
ORDER BY c.kind, c.side, c.offset
