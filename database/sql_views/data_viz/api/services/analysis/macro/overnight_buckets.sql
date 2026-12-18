-- Macro analytics — one index's response per size band of the overnight
-- S&P 500 move (外盘隔夜分档): the per-day pass-through rows of the index
-- grouped into the eight RIGHT-CLOSED bands of spx_overnight_pct (log %;
-- bounds carried in the row) — count, average open gap / session
-- (open→close) / day log return (gap + session = day), the share of up
-- days, and the NEXT day's close-to-close return with its up-day share
-- (the carry-over test: the last row has no next day), expanding over the
-- index's whole history. Every band is returned (a band the index never
-- saw carries n_sessions = 0 and NULL stats); the API NULLs the stats
-- below 10 sessions.
-- Serves GET /api/analysis/macro/overnight-buckets
-- args:
--   code: value text — the index code
    WITH r AS (
        SELECT p.code,
               p.open_gap_pct,
               p.ret_pct,
               p.intraday_pct,
               p.spx_overnight_pct,
               lead(p.ret_pct) OVER (PARTITION BY p.code ORDER BY p.date) AS next_ret_pct
        FROM analysis.macro_overnight_passthrough p
        WHERE p.code = {{code}}::text
          -- the 5y lookback cap (2026-12-15): the pooled corr / band
          -- counts read the trailing 5y of the table's latest row
          AND p.date >= (SELECT max(p2.date) - interval '5 years'
                         FROM analysis.macro_overnight_passthrough p2
                         WHERE p2.code = p.code)
    )
    SELECT r.code,
           b.bucket_no,
           b.lower_pct,
           b.upper_pct,
           count(r.code)            AS n_sessions,
           avg(r.open_gap_pct)      AS mean_open_gap_pct,
           avg(r.intraday_pct)      AS mean_intraday_pct,
           avg(r.ret_pct)           AS mean_ret_pct,
           avg((r.ret_pct > 0)::int)         AS up_rate,
           avg(r.next_ret_pct)::float8       AS mean_next_ret_pct,
           avg((r.next_ret_pct > 0)::int)::float8 AS next_up_rate
    FROM (VALUES (0, NULL::numeric,  -2::numeric),
                 (1,       -2::numeric,  -1::numeric),
                 (2,       -1::numeric, -0.5::numeric),
                 (3,     -0.5::numeric,   0::numeric),
                 (4,        0::numeric, 0.5::numeric),
                 (5,      0.5::numeric,   1::numeric),
                 (6,        1::numeric,   2::numeric),
                 (7,        2::numeric, NULL::numeric)) AS b(bucket_no, lower_pct, upper_pct)
    LEFT JOIN r
      ON r.spx_overnight_pct IS NOT NULL
     AND (b.lower_pct IS NULL OR r.spx_overnight_pct > b.lower_pct)
     AND (b.upper_pct IS NULL OR r.spx_overnight_pct <= b.upper_pct)
    GROUP BY r.code, b.bucket_no, b.lower_pct, b.upper_pct
    ORDER BY b.bucket_no
