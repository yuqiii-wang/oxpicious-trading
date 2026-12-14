-- Macro analytics — one index's TRANSMISSION CHAIN (外盘传导链): how the
-- overnight S&P 500 move reaches the index, link by link over the index's
-- whole history — the OPEN gap, the SESSION (open→close), the CLOSE
-- (close-to-close) and the NEXT day. Per link the Pearson corr and the
-- slope of the response on its driver (log % per log %):
--   gap         open gap on the overnight move        (corr² = the share of the gap's variance explained)
--   close       close-to-close on the overnight move
--   close_up / close_down    the same, up nights (move > 0) against down nights
--   fade_up / fade_down      the session on its own gap, positive against non-positive gaps
--               (a negative slope = the gap is given back intraday)
--   next_close / next_open   today's close against tomorrow's close / tomorrow's open
--   night_next_close         today's US night against tomorrow's close (the carry-over test)
--   cn_to_us    today's session against the US night that follows it (the loop back)
-- plus the two legs' means (close→open and open→close) and the up-day hit
-- rates after a ≤ −2% and a > +2% night with their counts. Statistics over
-- the rows with a US session in the overnight window; the next-day links
-- read the index's NEXT ROW whatever its window (the last row has none). A
-- code with no US-session row returns nothing.
-- Serves GET /api/analysis/macro/transmission-chain
-- args:
--   code: value text — the index code
    WITH base AS (
        SELECT p.open_gap_pct,
               p.intraday_pct,
               p.ret_pct,
               p.spx_overnight_pct,
               lead(p.open_gap_pct)      OVER w AS next_gap_pct,
               lead(p.ret_pct)           OVER w AS next_ret_pct,
               lead(p.spx_overnight_pct) OVER w AS next_spx_pct
        FROM analysis.macro_overnight_passthrough p
        WHERE p.code = {{code}}::text
        WINDOW w AS (PARTITION BY p.code ORDER BY p.date)
    ), r AS (
        SELECT *
        FROM base
        WHERE spx_overnight_pct IS NOT NULL
          AND open_gap_pct IS NOT NULL
          AND intraday_pct IS NOT NULL
          AND ret_pct IS NOT NULL
    ), s AS (
        SELECT 'gap' AS link, count(*) AS n,
               corr(open_gap_pct, spx_overnight_pct)          AS r,
               regr_slope(open_gap_pct, spx_overnight_pct)    AS beta
        FROM r
        UNION ALL
        SELECT 'close', count(*),
               corr(ret_pct, spx_overnight_pct),
               regr_slope(ret_pct, spx_overnight_pct)
        FROM r
        UNION ALL
        SELECT 'close_up', count(*),
               corr(ret_pct, spx_overnight_pct),
               regr_slope(ret_pct, spx_overnight_pct)
        FROM r
        WHERE spx_overnight_pct > 0
        UNION ALL
        SELECT 'close_down', count(*),
               corr(ret_pct, spx_overnight_pct),
               regr_slope(ret_pct, spx_overnight_pct)
        FROM r
        WHERE spx_overnight_pct <= 0
        UNION ALL
        SELECT 'fade_up', count(*),
               corr(intraday_pct, open_gap_pct),
               regr_slope(intraday_pct, open_gap_pct)
        FROM r
        WHERE open_gap_pct > 0
        UNION ALL
        SELECT 'fade_down', count(*),
               corr(intraday_pct, open_gap_pct),
               regr_slope(intraday_pct, open_gap_pct)
        FROM r
        WHERE open_gap_pct <= 0
        UNION ALL
        SELECT 'next_close', count(*),
               corr(next_ret_pct, ret_pct),
               regr_slope(next_ret_pct, ret_pct)
        FROM r
        WHERE next_ret_pct IS NOT NULL
        UNION ALL
        SELECT 'next_open', count(*),
               corr(next_gap_pct, ret_pct),
               regr_slope(next_gap_pct, ret_pct)
        FROM r
        WHERE next_gap_pct IS NOT NULL
        UNION ALL
        SELECT 'night_next_close', count(*),
               corr(next_ret_pct, spx_overnight_pct),
               regr_slope(next_ret_pct, spx_overnight_pct)
        FROM r
        WHERE next_ret_pct IS NOT NULL
        UNION ALL
        SELECT 'cn_to_us', count(*),
               corr(next_spx_pct, intraday_pct),
               regr_slope(next_spx_pct, intraday_pct)
        FROM r
        WHERE next_spx_pct IS NOT NULL
    ), m AS (
        SELECT count(*)                                        AS n,
               avg(open_gap_pct)                               AS mean_gap_pct,
               avg(intraday_pct)                               AS mean_intraday_pct,
               count(*) FILTER (WHERE spx_overnight_pct <= -2) AS n_le_m2,
               count(*) FILTER (WHERE spx_overnight_pct > 2)   AS n_gt_p2,
               avg((ret_pct > 0)::int)      FILTER (WHERE spx_overnight_pct <= -2) AS up_rate_le_m2,
               avg((ret_pct > 0)::int)      FILTER (WHERE spx_overnight_pct > 2)   AS up_rate_gt_p2,
               avg((open_gap_pct > 0)::int) FILTER (WHERE spx_overnight_pct <= -2) AS gap_up_rate_le_m2,
               avg((open_gap_pct > 0)::int) FILTER (WHERE spx_overnight_pct > 2)   AS gap_up_rate_gt_p2
        FROM r
    )
    SELECT m.n                                                        AS n,
           m.mean_gap_pct::float8                                     AS mean_gap_pct,
           m.mean_intraday_pct::float8                                AS mean_intraday_pct,
           m.n_le_m2,
           m.n_gt_p2,
           m.up_rate_le_m2::float8,
           m.gap_up_rate_le_m2::float8,
           m.up_rate_gt_p2::float8,
           m.gap_up_rate_gt_p2::float8,
           gap.n             AS gap_n,
           gap.r             AS gap_corr,
           gap.beta          AS gap_beta,
           gap.r * gap.r     AS gap_r2,
           clz.n             AS close_n,
           clz.r             AS close_corr,
           clz.beta          AS close_beta,
           clz.r * clz.r     AS close_r2,
           close_up.n        AS close_up_n,
           close_up.beta     AS close_beta_up_nights,
           close_down.n      AS close_down_n,
           close_down.beta   AS close_beta_down_nights,
           fade_up.n         AS fade_up_n,
           fade_up.beta      AS fade_slope_up_gap,
           fade_down.n       AS fade_down_n,
           fade_down.beta    AS fade_slope_down_gap,
           next_close.r      AS next_close_corr,
           next_open.r       AS next_open_corr,
           night_next_close.r AS night_next_close_corr,
           cn_to_us.r        AS cn_to_us_corr
    FROM m
    JOIN s AS gap              ON gap.link = 'gap'
    JOIN s AS clz              ON clz.link = 'close'
    JOIN s AS close_up         ON close_up.link = 'close_up'
    JOIN s AS close_down       ON close_down.link = 'close_down'
    JOIN s AS fade_up          ON fade_up.link = 'fade_up'
    JOIN s AS fade_down        ON fade_down.link = 'fade_down'
    JOIN s AS next_close       ON next_close.link = 'next_close'
    JOIN s AS next_open        ON next_open.link = 'next_open'
    JOIN s AS night_next_close ON night_next_close.link = 'night_next_close'
    JOIN s AS cn_to_us         ON cn_to_us.link = 'cn_to_us'
    WHERE m.n > 0
