-- Debt analytics — ONE series' (curve x tenor) RSI history-rank PERIODS
-- under the INCREMENTAL PERIOD COUNTER (user-directed 2026-12-02; the
-- canonical semantics are analysis.trends.periods.RsiRankPeriods, which
-- this view mirrors step by step and is A/B-validated against — the
-- MA-Spread extras/rsi_periods view's twin over analysis.debt_rsi_ranks).
--
--   base      the series' business-day count N (the ranks table's rows
--             within the trailing 5y of the series' latest session — the
--             2026-12-15 lookback cap; N moves with max(rk) ≈ the
--             trailing rank distribution's count).
--   unit      ONE period = ONE unit against N: "10%" asks for
--             ceil(5% x N) rise + ceil(5% x N) drop periods.
--   ladder    start at the chip's own DAY threshold t = pct (the date
--             mode's cutoff, cut_w = ceil(t/2 x N_w) per RSI window);
--             count the periods; if either side is short pick up
--             another 5% (t += 0.05) and count again — until BOTH
--             sides reach the target, capped at t = 100% (there
--             reached = false).
--   period    a maximal run of CONSECUTIVE same-side qualifying days,
--             at most 5 days (a longer run splits into 5-day segments).
--   fill      the RSI windows in FILL ORDER (the unpivot's win_ord):
--             the first window's periods take their dates; a later
--             window contributes only on the OTHER dates.
--
-- rise = the yield RSI stretched HIGH (rates high / bond price low),
-- drop = its mirror. FLOAT PARITY: the ladder and the cutoffs are
-- float8 arithmetic in the py module's operation order.
-- Serves GET /api/analysis/debt/rsi-periods.
-- args:
--   code: value text — the curve key (static.debt_classification.code)
--   tenor: value smallint — the 'bond_tenor' label code
--   pct: value float8 — the picked Top-% fraction (the period target)
--   unpivot: fragment — one SELECT per picked window in FILL ORDER over
--            seq (rsiPeriodsUnpivotSql): <win> AS rsi_window,
--            <ord> AS win_ord, rank_yrsi_<win> AS rk
    WITH seq AS (
      SELECT r.curve,
             r.tenor,
             r.date,
             row_number() OVER (PARTITION BY r.curve, r.tenor
                                ORDER BY r.date) AS p,
             count(*)     OVER (PARTITION BY r.curve, r.tenor) AS biz_days,
             r.rank_yrsi_30,
             r.rank_yrsi_25,
             r.rank_yrsi_6,
             -- the LONG windows (2026-12-16, the debt-window study — the
             -- unpivot fragment names any picked window's rank column,
             -- so seq must carry every registry column)
             r.rank_yrsi_60,
             r.rank_yrsi_90
      FROM analysis.debt_rsi_ranks r
      WHERE r.curve = {{code}}::text
        AND r.tenor = {{tenor}}::smallint
        -- the 5y lookback cap (2026-12-15): the pooled periods count
        -- only the trailing 5y of the series' own latest session
        AND r.date >= (SELECT max(r2.date) - interval '5 years'
                       FROM analysis.debt_rsi_ranks r2
                       WHERE r2.curve = {{code}}::text
                         AND r2.tenor = {{tenor}}::smallint)
    ),
    unp AS (
      {{unpivot}}
    ),
    cuts AS (
      SELECT n.curve, n.tenor, n.rsi_window, n.n, l.t,
             ceil((l.t / 2) * n.n) AS cut
      FROM (
        SELECT curve, tenor, rsi_window, max(rk) AS n
        FROM unp
        GROUP BY curve, tenor, rsi_window
      ) n
      CROSS JOIN (
        SELECT DISTINCT least({{pct}}::float8 + 0.05::float8 * k, 1.0::float8) AS t
        FROM generate_series(0, 20) AS k
      ) l
    ),
    cls AS (
      SELECT u.curve, u.tenor, u.date, u.p, u.biz_days, c.t, u.win_ord, u.rsi_window,
             coalesce((u.rk <= c.cut)::int
                      - (u.rk > c.cut AND u.rk > c.n - c.cut)::int, 0) AS side
      FROM unp u
      JOIN cuts c
        ON c.curve = u.curve
       AND c.tenor = u.tenor
       AND c.rsi_window = u.rsi_window
    ),
    prim AS (
      SELECT curve, tenor, date, p, biz_days, t,
             (min(ARRAY[win_ord, side]) FILTER (WHERE side <> 0))[1] AS win_ord,
             (min(ARRAY[win_ord, side]) FILTER (WHERE side <> 0))[2] AS side
      FROM cls
      GROUP BY curve, tenor, date, p, biz_days, t
    ),
    runs AS (
      SELECT pr.*,
             pr.p - row_number() OVER (PARTITION BY pr.curve, pr.tenor, pr.t,
                                                 pr.win_ord, pr.side
                                        ORDER BY pr.p) AS grp
      FROM prim pr
      WHERE pr.win_ord IS NOT NULL
    ),
    numbered AS (
      SELECT rn.*,
             row_number() OVER (PARTITION BY rn.curve, rn.tenor, rn.t, rn.win_ord,
                                                 rn.side, rn.grp
                                ORDER BY rn.p) AS d
      FROM runs rn
    ),
    per AS (
      SELECT curve, tenor, t, win_ord, side, grp, (d - 1) / 5 AS chunk,
             min(date) AS start_date, max(date) AS end_date, count(*)::int AS days
      FROM numbered
      GROUP BY curve, tenor, t, win_ord, side, grp, (d - 1) / 5
    ),
    base AS (
      SELECT DISTINCT curve, tenor, biz_days FROM seq
    ),
    counts AS (
      SELECT curve, tenor, t,
             count(*) FILTER (WHERE side = 1)::int  AS rise_n,
             count(*) FILTER (WHERE side = -1)::int AS drop_n,
             sum(days)::int AS days
      FROM per
      GROUP BY curve, tenor, t
    ),
    pick AS (
      SELECT b.curve, b.tenor, b.biz_days,
             ceil(({{pct}}::float8 / 2) * b.biz_days)::int AS target,
             coalesce(min(c.t) FILTER (
                 WHERE c.rise_n >= ceil(({{pct}}::float8 / 2) * b.biz_days)
                   AND c.drop_n >= ceil(({{pct}}::float8 / 2) * b.biz_days)),
                      1.0::float8) AS t,
             count(c.t) FILTER (
                 WHERE c.rise_n >= ceil(({{pct}}::float8 / 2) * b.biz_days)
                   AND c.drop_n >= ceil(({{pct}}::float8 / 2) * b.biz_days)) > 0 AS reached
      FROM base b
      LEFT JOIN counts c ON c.curve = b.curve AND c.tenor = b.tenor
      GROUP BY b.curve, b.tenor, b.biz_days
    ),
    win AS (
      SELECT DISTINCT curve, tenor, win_ord, rsi_window FROM unp
    )
    SELECT w.rsi_window,
           pr.side,
           pr.start_date,
           pr.end_date,
           pr.days,
           row_number() OVER (PARTITION BY pk.curve, pk.tenor, w.rsi_window, pr.side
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
      ON c.curve = pk.curve AND c.tenor = pk.tenor AND c.t = pk.t
    LEFT JOIN per pr
      ON pr.curve = pk.curve AND pr.tenor = pk.tenor AND pr.t = pk.t
    LEFT JOIN win w
      ON w.curve = pk.curve AND w.tenor = pk.tenor AND w.win_ord = pr.win_ord
    ORDER BY w.rsi_window NULLS LAST, pr.side DESC, pr.start_date
