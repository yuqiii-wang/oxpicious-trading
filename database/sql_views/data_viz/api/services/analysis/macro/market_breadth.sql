-- Macro analytics — the CN market's BREADTH behind the US night (外盘传导广度):
-- per size band of the overnight S&P 500 move (the eight RIGHT-CLOSED bands,
-- bounds carried in the row), the number of days and, averaged over the
-- days, how many indices traded and what share of them OPENED in the US
-- night's direction, CLOSED in it, and moved the same way during the
-- session. A day's US move is the move MOST indices carry — the plain
-- overnight window; an index whose previous bar is older (it skipped a
-- session) carries a cumulative move and sits that day out, so a day is
-- never split in two. Every index of the pass-through table enters.
-- The 2026-12-05 impact study's reading: a big night opens nearly the
-- whole market its way and the session gives part of it back.
-- Serves GET /api/analysis/macro/market-breadth
-- args: none
    WITH d0 AS (
        SELECT p.date,
               p.spx_overnight_pct,
               p.open_gap_pct,
               p.ret_pct,
               p.intraday_pct
        FROM analysis.macro_overnight_passthrough p
        WHERE p.spx_overnight_pct IS NOT NULL
          -- the 5y lookback cap (2026-12-15): the pooled band counts
          -- read the trailing 5y of the table's latest row
          AND p.date >= (SELECT max(p2.date) - interval '5 years'
                         FROM analysis.macro_overnight_passthrough p2)
          AND p.open_gap_pct IS NOT NULL
          AND p.ret_pct IS NOT NULL
          AND p.intraday_pct IS NOT NULL
    ), per_move AS (
        SELECT d0.date,
               d0.spx_overnight_pct AS spx,
               count(*) AS n,
               avg((sign(d0.open_gap_pct)  = sign(d0.spx_overnight_pct))::int) AS gap_follow,
               avg((sign(d0.ret_pct)       = sign(d0.spx_overnight_pct))::int) AS close_follow,
               avg((sign(d0.intraday_pct)  = sign(d0.spx_overnight_pct))::int) AS intraday_follow
        FROM d0
        GROUP BY d0.date, d0.spx_overnight_pct
    ), d AS (
        -- the day's move = the move most indices carry
        SELECT DISTINCT ON (date) date, spx, n, gap_follow, close_follow, intraday_follow
        FROM per_move
        ORDER BY date, n DESC, spx
    )
    SELECT b.bucket_no,
           b.lower_pct,
           b.upper_pct,
           count(d.date)        AS n_days,
           avg(d.n)::float8     AS mean_indices,
           avg(d.gap_follow)::float8       AS open_follow_rate,
           avg(d.close_follow)::float8     AS close_follow_rate,
           avg(d.intraday_follow)::float8  AS intraday_follow_rate
    FROM (VALUES (0, NULL::numeric,  -2::numeric),
                 (1,       -2::numeric,  -1::numeric),
                 (2,       -1::numeric, -0.5::numeric),
                 (3,     -0.5::numeric,   0::numeric),
                 (4,        0::numeric, 0.5::numeric),
                 (5,      0.5::numeric,   1::numeric),
                 (6,        1::numeric,   2::numeric),
                 (7,        2::numeric, NULL::numeric)) AS b(bucket_no, lower_pct, upper_pct)
    LEFT JOIN d
      ON (b.lower_pct IS NULL OR d.spx > b.lower_pct)
     AND (b.upper_pct IS NULL OR d.spx <= b.upper_pct)
    GROUP BY b.bucket_no, b.lower_pct, b.upper_pct
    ORDER BY b.bucket_no
