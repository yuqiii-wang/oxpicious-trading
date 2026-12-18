-- Macro analytics — one index's CHANNEL EXPOSURE (外盘传导渠道): for each
-- overnight driver (S&P 500, NASDAQ, USD index, US 10Y, COMEX gold,
-- Bitcoin — the sessions labelled in [prev bar date, date)):
--   the SIMPLE corr of its overnight move with the index's OPEN gap and
--   with its close-to-close return, the gap's slope on it (log % per
--   driver unit), and the driver's OWN link — the corr left once the S&P
--   500 night is partialed out (gap_corr_own / close_corr_own: the partial
--   corr; NULL for the S&P 500 itself, whose own link is its simple corr —
--   read it as COALESCE(gap_corr_own, gap_corr)). The simple stats read the
--   sessions with the gap, the day return and the driver's night on record
--   (n — the study's row set); the own link adds the S&P 500's (n_own).
-- The STABILITY of the own link over the index's half-years (halves with
--   fewer than 20 sessions left out): `halves`, in how many it keeps its
--   whole-history sign (`halves_same_sign`) and in how many it also tests
--   at |t| >= 2 (`halves_sig`, t = r * sqrt(n - 3) / sqrt(1 - r^2)).
-- The 2026-12-05 impact study's reading: a channel keeps a SIGNIFICANT
-- link nearly everywhere (the S&P 500: 13 of 14 half-years on 000001), an
-- episode in a few (gold 4, the USD index 4, US 10Y 2, NASDAQ 1). The sign
-- alone does not separate them — an own link this small tests at t ~ 0.5-1
-- per half-year, so its sign flips on noise (gold keeps it in 12 of 14).
-- Serves GET /api/analysis/macro/channel-exposure
-- args:
--   code: value text — the index code
    WITH r AS (
        SELECT p.open_gap_pct,
               p.ret_pct,
               p.spx_overnight_pct AS spx,
               extract(year from p.date)::int * 2 + (extract(month from p.date) > 6)::int AS half,
               v.driver_no,
               v.driver,
               v.x
        FROM analysis.macro_overnight_passthrough p
        CROSS JOIN LATERAL (VALUES (1, 'spx',  p.spx_overnight_pct),
                            (2, 'ixic', p.ixic_overnight_pct),
                            (3, 'dxy',  p.dxy_overnight_pct),
                            (4, 'us10', p.us10_overnight_bp),
                            (5, 'gc',   p.gc_overnight_pct),
                            (6, 'btc',  p.btc_overnight_pct)) AS v(driver_no, driver, x)
        WHERE p.code = {{code}}::text
          AND p.open_gap_pct IS NOT NULL
          AND p.ret_pct IS NOT NULL
          AND v.x IS NOT NULL
          -- the 5y lookback cap (2026-12-15): the pooled corr / sign
          -- counts read the trailing 5y of the index's own latest row
          AND p.date >= (SELECT max(p2.date) - interval '5 years'
                         FROM analysis.macro_overnight_passthrough p2
                         WHERE p2.code = p.code)
    ), s AS (
        -- per driver over the 5y window (half NULL) and per half-year
        SELECT driver_no,
               driver,
               half,
               count(*)                                                    AS n,
               count(spx)                                                  AS n_own,
               corr(open_gap_pct, x)                                       AS gap_corr,
               regr_slope(open_gap_pct, x)                                 AS gap_beta,
               corr(ret_pct, x)                                            AS close_corr,
               -- the three correlations of each partial read ONE row set: the
               -- sessions with the S&P 500 night on record (the FILTER keeps
               -- the first term off the driver's US-holiday sessions)
               (corr(open_gap_pct, x) FILTER (WHERE spx IS NOT NULL)
                    - corr(open_gap_pct, spx) * corr(x, spx))
                   / NULLIF(sqrt((1 - corr(open_gap_pct, spx) ^ 2)
                                 * (1 - corr(x, spx) ^ 2)), 0)             AS gap_corr_own,
               (corr(ret_pct, x) FILTER (WHERE spx IS NOT NULL)
                    - corr(ret_pct, spx) * corr(x, spx))
                   / NULLIF(sqrt((1 - corr(ret_pct, spx) ^ 2)
                                 * (1 - corr(x, spx) ^ 2)), 0)             AS close_corr_own
        FROM r
        GROUP BY GROUPING SETS ((driver_no, driver), (driver_no, driver, half))
    ), tot AS (
        SELECT driver_no,
               driver,
               n,
               n_own,
               gap_corr,
               gap_beta,
               close_corr,
               gap_corr_own,
               close_corr_own,
               COALESCE(gap_corr_own, gap_corr)                            AS link
        FROM s
        WHERE half IS NULL
    ), stab AS (
        SELECT h.driver_no,
               count(*)                                                              AS halves,
               count(*) FILTER (WHERE sign(COALESCE(h.gap_corr_own, h.gap_corr)) = sign(t.link))
                                                                                      AS halves_same_sign,
               count(*) FILTER (WHERE sign(COALESCE(h.gap_corr_own, h.gap_corr)) = sign(t.link)
                                  AND abs(COALESCE(h.gap_corr_own, h.gap_corr))
                                      * sqrt(h.n_own - 3)
                                      / NULLIF(sqrt(1 - COALESCE(h.gap_corr_own, h.gap_corr) ^ 2), 0) >= 2)
                                                                                      AS halves_sig
        FROM s h
        JOIN tot t USING (driver_no)
        WHERE h.half IS NOT NULL
          AND h.n_own >= 20
        GROUP BY h.driver_no
    )
    SELECT t.driver, t.n, t.gap_corr, t.gap_beta, t.close_corr,
           t.gap_corr_own, t.close_corr_own,
           s.halves, s.halves_same_sign, s.halves_sig
    FROM tot t
    LEFT JOIN stab s USING (driver_no)
    ORDER BY t.driver_no
