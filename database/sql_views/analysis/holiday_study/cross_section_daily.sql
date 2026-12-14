-- Holiday / weekend study pipeline (analysis.holiday_study) — the
-- per-session CROSS-SECTION of one run scope: how the scope's codes
-- returned on each candidate session (counts, median / mean / trimmed
-- mean of the percent change). The table and its return column are
-- fragment args from the pipeline config (stats.{etf,index,stock}
-- _basic_stats — the same return shape on all three). Codes with a NULL
-- change (suspended / placeholder rows) drop out of every figure; the
-- trimmed mean leaves out |ret| >= 20 percent rows (a new listing's
-- first-day jump). Candidate sessions are BOUND (date = ANY) — the run
-- already holds them, so the date index serves the read.
-- Executed by analysis/holiday_study/fetch.py (HolidayStudySources
-- .fetch_cross_section).
-- args: bars_table: fragment — SEC_TYPE_SOURCES[sec_type].bars_table
--       ret_col: fragment — SEC_TYPE_SOURCES[sec_type].ret_col
--       codes: value text[] — the run's code scope
--       dates: value date[] — the candidate sessions
    SELECT s.date,
           extract(epoch from s.date)::float8 AS date_epoch,
           count(*)::bigint AS n_codes,
           count(*) FILTER (WHERE s.{{ret_col}} > 0)::float8 AS up,
           count(*) FILTER (WHERE s.{{ret_col}} < 0)::float8 AS down,
           percentile_cont(0.5) WITHIN GROUP (ORDER BY s.{{ret_col}})::float8 AS median_ret,
           avg(s.{{ret_col}})::float8 AS mean_ret,
           avg(s.{{ret_col}}) FILTER (WHERE abs(s.{{ret_col}}) < 20)::float8 AS trimmed_mean_ret
    FROM {{bars_table}} s
    WHERE s.code = ANY({{codes}}::text[])
      AND s.date = ANY({{dates}}::date[])
      AND s.{{ret_col}} IS NOT NULL
    GROUP BY s.date
    ORDER BY s.date
