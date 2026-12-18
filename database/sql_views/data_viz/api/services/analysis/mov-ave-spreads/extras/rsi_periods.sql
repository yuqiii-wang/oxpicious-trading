-- MA-Spread "rsi periods" — one code's RSI history-rank PERIODS under the
-- INCREMENTAL PERIOD COUNTER (user-directed 2026-12-02; the canonical
-- semantics are analysis.trends.periods.RsiRankPeriods, which this view
-- mirrors step by step and is A/B-validated against).
--
--   base      the code's business-day count N (the ranks table's rows).
--   unit      ONE period = ONE unit against N: "10%" asks for
--             ceil(5% x N) rise + ceil(5% x N) drop periods.
--   ladder    start at the chip's own DAY threshold t = pct (the date
--             mode's cutoff, cut_w = ceil(t/2 x N_w) per window); count
--             the periods; if either side is short pick up another 5%
--             (t += 0.05) and count again — until BOTH sides reach the
--             target, capped at t = 100% (there reached = false).
--   period    a maximal run of CONSECUTIVE same-side qualifying days,
--             at most 5 days (a longer run splits into 5-day segments).
--   fill      the windows in FILL ORDER (the unpivot's win_ord): the
--             first window's periods take their dates; a later window
--             contributes only on the OTHER dates (a date belongs to
--             the first window under which it qualifies at t).
--
-- FLOAT PARITY: the ladder and the cutoffs are float8 arithmetic in
-- the py module's operation order (0.05::float8 * k — never numeric).
-- Serves GET /api/analysis/mov-ave-spread/rsi-periods.
-- args:
--   sec_type: value int — static.label_dim sec_type SMALLINT code (secTypeParam)
--   codes: value text[] — the code variants to chart (codeVariants)
--   pct: value float8 — the picked Top-% fraction (the period target)
--   unpivot: fragment — one SELECT per picked window in FILL ORDER
--            over seq (rsiPeriodsUnpivotSql): <win> AS rsi_window,
--            <ord> AS win_ord, rank_rsi_<win>days AS rk
    WITH seq AS (
      SELECT r.sec_type,
             r.code,
             r.date,
             row_number() OVER (PARTITION BY r.sec_type, r.code
                                ORDER BY r.date) AS p,
             count(*)     OVER (PARTITION BY r.sec_type, r.code) AS biz_days,
             r.rank_rsi_3days,
             r.rank_rsi_6days,
             r.rank_rsi_10days,
             r.rank_rsi_14days,
             r.rank_rsi_20days,
             r.rank_rsi_60days
      FROM analysis.mov_ave_rsi_ranks r
      WHERE r.sec_type = {{sec_type}}
        -- the 5y lookback cap (2026-12-15): the pooled periods count
        -- only the trailing 5y of the code's own latest rank row
        AND r.date >= (SELECT max(r2.date) - interval '5 years'
                       FROM analysis.mov_ave_rsi_ranks r2
                       WHERE r2.sec_type = {{sec_type}}
                         AND r2.code = r.code)
        AND r.code = ANY({{codes}}::text[])
    ),
    unp AS (
      {{unpivot}}
    ),
    cuts AS (
      -- per (code, window, ladder step): the window's own day cutoff
      SELECT n.sec_type, n.code, n.rsi_window, n.n, l.t,
             ceil((l.t / 2) * n.n) AS cut
      FROM (
        SELECT sec_type, code, rsi_window, max(rk) AS n
        FROM unp
        GROUP BY sec_type, code, rsi_window
      ) n
      CROSS JOIN (
        SELECT DISTINCT least({{pct}}::float8 + 0.05::float8 * k, 1.0::float8) AS t
        FROM generate_series(0, 20) AS k
      ) l
    ),
    cls AS (
      -- side at (window, step): +1 rise / -1 drop / 0 not qualifying
      -- (the rise leg's rk > cut guard keeps the sides exclusive; a
      -- NULL rank falls to 0 through the coalesce)
      SELECT u.sec_type, u.code, u.date, u.p, u.biz_days, c.t, u.win_ord, u.rsi_window,
             coalesce((u.rk <= c.cut)::int
                      - (u.rk > c.cut AND u.rk > c.n - c.cut)::int, 0) AS side
      FROM unp u
      JOIN cuts c
        ON c.sec_type = u.sec_type
       AND c.code = u.code
       AND c.rsi_window = u.rsi_window
    ),
    prim AS (
      -- the FILL: a date's window = the first in fill order under
      -- which it qualifies at the step (lexicographic min of
      -- [ord, side] over the qualifying windows); NULL = uncovered
      SELECT sec_type, code, date, p, biz_days, t,
             (min(ARRAY[win_ord, side]) FILTER (WHERE side <> 0))[1] AS win_ord,
             (min(ARRAY[win_ord, side]) FILTER (WHERE side <> 0))[2] AS side
      FROM cls
      GROUP BY sec_type, code, date, p, biz_days, t
    ),
    runs AS (
      -- gap-and-islands on the traded-day ordinal: consecutive
      -- qualifying days of one (window, side) share a grp
      SELECT pr.*,
             pr.p - row_number() OVER (PARTITION BY pr.sec_type, pr.code, pr.t,
                                                 pr.win_ord, pr.side
                                        ORDER BY pr.p) AS grp
      FROM prim pr
      WHERE pr.win_ord IS NOT NULL
    ),
    numbered AS (
      SELECT rn.*,
             row_number() OVER (PARTITION BY rn.sec_type, rn.code, rn.t, rn.win_ord,
                                                 rn.side, rn.grp
                                ORDER BY rn.p) AS d
      FROM runs rn
    ),
    per AS (
      -- the <= 5-day segments
      SELECT sec_type, code, t, win_ord, side, grp, (d - 1) / 5 AS chunk,
             min(date) AS start_date, max(date) AS end_date, count(*)::int AS days
      FROM numbered
      GROUP BY sec_type, code, t, win_ord, side, grp, (d - 1) / 5
    ),
    base AS (
      SELECT DISTINCT sec_type, code, biz_days FROM seq
    ),
    counts AS (
      SELECT sec_type, code, t,
             count(*) FILTER (WHERE side = 1)::int  AS rise_n,
             count(*) FILTER (WHERE side = -1)::int AS drop_n,
             sum(days)::int AS days
      FROM per
      GROUP BY sec_type, code, t
    ),
    pick AS (
      -- the first ladder step where BOTH sides reach the target; the
      -- 100% cap (reached = false) when none does
      SELECT b.sec_type, b.code, b.biz_days,
             ceil(({{pct}}::float8 / 2) * b.biz_days)::int AS target,
             coalesce(min(c.t) FILTER (
                 WHERE c.rise_n >= ceil(({{pct}}::float8 / 2) * b.biz_days)
                   AND c.drop_n >= ceil(({{pct}}::float8 / 2) * b.biz_days)),
                      1.0::float8) AS t,
             count(c.t) FILTER (
                 WHERE c.rise_n >= ceil(({{pct}}::float8 / 2) * b.biz_days)
                   AND c.drop_n >= ceil(({{pct}}::float8 / 2) * b.biz_days)) > 0 AS reached
      FROM base b
      LEFT JOIN counts c ON c.sec_type = b.sec_type AND c.code = b.code
      GROUP BY b.sec_type, b.code, b.biz_days
    ),
    win AS (
      SELECT DISTINCT sec_type, code, win_ord, rsi_window FROM unp
    )
    -- the picked step's periods + the verdict columns on every row
    -- (a code with no periods at all keeps ONE all-NULL period row)
    SELECT w.rsi_window,
           pr.side,
           pr.start_date,
           pr.end_date,
           pr.days,
           row_number() OVER (PARTITION BY pk.sec_type, pk.code, w.rsi_window, pr.side
                              ORDER BY pr.start_date)::int AS period_no,
           pk.t       AS day_pct,
           pk.reached,
           pk.biz_days::int AS biz_days,
           pk.target,
           coalesce(c.rise_n, 0) AS rise_n,
           coalesce(c.drop_n, 0) AS drop_n,
           coalesce(c.days, 0)   AS total_days
    FROM pick pk
    LEFT JOIN counts c
      ON c.sec_type = pk.sec_type AND c.code = pk.code AND c.t = pk.t
    LEFT JOIN per pr
      ON pr.sec_type = pk.sec_type AND pr.code = pk.code AND pr.t = pk.t
    LEFT JOIN win w
      ON w.sec_type = pk.sec_type AND w.code = pk.code AND w.win_ord = pr.win_ord
    ORDER BY w.rsi_window NULLS LAST, pr.side DESC, pr.start_date
