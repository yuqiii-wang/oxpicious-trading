-- Macro analytics — one index's STATE DEPENDENCE (外盘传导的状态依赖):
-- in which CN-side state the overnight S&P 500 move passes through. Four
-- states, each KNOWN AT THE OPEN of the session (built off the previous
-- rows only; the first 20 rows of an index carry no state), and for every
-- state the corr of the overnight move with the index's OPEN gap and with
-- its close-to-close return plus both slopes:
--   trend        the previous close against the 20-session mean of closes
--                ending at it (below_ma20 / above_ma20)
--   run20        the previous 20 sessions' log return (%, width_bucket:
--                down <= -3 < flat <= 3 < up)
--   turnover     the previous session's trading amount against the
--                20-session mean ending at it (low <= 0.8 < normal <= 1.2
--                < high — 缩量 / 放量)
--   volatility   tercile of the previous 20 sessions' return stdev over
--                the index's trailing 5y (the 2026-12-15 lookback cap;
--                was the whole defined history; ntile 3: calm / mid /
--                volatile)
-- The 2026-12-05 impact study's reading: the corr — how much of the move
-- the night explains — is highest when the CN index is quiet and weak,
-- lowest when it is busy with its own story (放量, volatile, rallying);
-- the gap's slope stays far more stable than the corr. state_no is the
-- display order of the state inside its dimension.
-- Serves GET /api/analysis/macro/state-dependence
-- args:
--   code: value text — the index code
    WITH b AS (
        SELECT p.date,
               p.open_gap_pct,
               p.ret_pct,
               p.spx_overnight_pct,
               row_number()            OVER w    AS rn,
               lag(p.close)            OVER w    AS prev_close,
               lag(p.close, 21)        OVER w    AS close_20_back,
               lag(a.trading_amount)   OVER w    AS prev_amt,
               avg(p.close)            OVER w20p AS ma20_raw,
               avg(a.trading_amount)   OVER w20p AS amt_ma20_raw,
               stddev_samp(p.ret_pct)  OVER w20p AS rv20_raw
        FROM analysis.macro_overnight_passthrough p
        LEFT JOIN stats.index_basic_stats a
               ON a.code = p.code AND a.date = p.date
        WHERE p.code = {{code}}::text
          -- the 5y lookback cap (2026-12-15): the states pool (and the
          -- rv20 volatility tercile) read the trailing 5y of the
          -- index's own latest row
          AND p.date >= (SELECT max(p2.date) - interval '5 years'
                         FROM analysis.macro_overnight_passthrough p2
                         WHERE p2.code = p.code)
        WINDOW w    AS (PARTITION BY p.code ORDER BY p.date),
               w20p AS (PARTITION BY p.code ORDER BY p.date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING)
    ), st AS (
        SELECT b.*,
               -- a state needs its full look-back: an average over a short
               -- frame is not a 20-session mean
               b.ma20_raw   / NULLIF((b.rn > 20)::int, 0)   AS trend_ma20,
               b.amt_ma20_raw / NULLIF((b.rn > 20)::int, 0) AS turnover_ma20,
               b.rv20_raw   / NULLIF((b.rn > 20)::int, 0)   AS rv20,
               ln(b.prev_close / b.close_20_back) * 100.0   AS run20
        FROM b
    ), terc AS (
        -- terciles of the defined stdevs only (a window ntile would rank
        -- the undefined rows into buckets as well)
        SELECT s.date,
               ntile(3) OVER (ORDER BY s.rv20) AS vol_terc
        FROM st s
        WHERE s.rv20 IS NOT NULL
    ), keyed AS (
        SELECT s.*,
               s.prev_amt / s.turnover_ma20 AS amt_ratio,
               t.vol_terc
        FROM st s
        LEFT JOIN terc t ON t.date = s.date
    ), long AS (
        SELECT 1 AS dim_no, 'trend' AS dimension, l.state_no, l.state, k.*
        FROM keyed k
        JOIN (VALUES (0, 'below_ma20'), (1, 'above_ma20')) AS l(state_no, state)
          ON l.state_no = (k.prev_close > k.trend_ma20)::int
        UNION ALL
        SELECT 2, 'run20', l.state_no, l.state, k.*
        FROM keyed k
        JOIN (VALUES (0, 'down'), (1, 'flat'), (2, 'up')) AS l(state_no, state)
          ON l.state_no = width_bucket(k.run20, ARRAY[-3.0::float8, 3.0::float8])
        UNION ALL
        SELECT 3, 'turnover', l.state_no, l.state, k.*
        FROM keyed k
        JOIN (VALUES (0, 'low'), (1, 'normal'), (2, 'high')) AS l(state_no, state)
          ON l.state_no = width_bucket(k.amt_ratio, ARRAY[0.8, 1.2])
        UNION ALL
        SELECT 4, 'volatility', l.state_no, l.state, k.*
        FROM keyed k
        JOIN (VALUES (1, 'calm'), (2, 'mid'), (3, 'volatile')) AS l(state_no, state)
          ON l.state_no = k.vol_terc
    )
    SELECT l.dimension,
           l.dim_no,
           l.state_no,
           l.state,
           count(*)                                             AS n,
           corr(l.open_gap_pct, l.spx_overnight_pct)            AS gap_corr,
           regr_slope(l.open_gap_pct, l.spx_overnight_pct)      AS gap_beta,
           corr(l.ret_pct, l.spx_overnight_pct)                 AS close_corr,
           regr_slope(l.ret_pct, l.spx_overnight_pct)           AS close_beta
    FROM long l
    WHERE l.spx_overnight_pct IS NOT NULL
      AND l.open_gap_pct IS NOT NULL
      AND l.ret_pct IS NOT NULL
    GROUP BY l.dimension, l.dim_no, l.state_no, l.state
    ORDER BY l.dim_no, l.state_no
