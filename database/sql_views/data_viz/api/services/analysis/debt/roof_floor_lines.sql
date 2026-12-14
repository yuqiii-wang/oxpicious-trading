-- Debt analytics — ONE series' (curve x tenor) roof/floor ANCHOR LINES
-- (analysis.debt_roof_floor_lines at the picked series), pivoted per
-- window off the table's own dates — the lines rows carry the yield
-- level themselves (yield_pct), so the view self-spines. The
-- PERIOD-INVARIANT SHORT-TERM SIGNAL RULE columns ride along (MAX over
-- the window rows — one value per date) with the read-time in-high-
-- streak flag (the band-break episode test of the same series, the
-- yield-streaks registry — derived here so the flag always agrees with
-- the wholesale-rebuilt episodes).
-- Every level is a YIELD level (%): the roof is the window's resistance
-- on the YIELD (rates stretched high = the bond at its year-low price).
-- Serves GET /api/analysis/debt/roof-floor (metrics=lines)
-- args:
--   code: value text — the curve key (static.debt_classification.code)
--   tenor: value smallint — the 'bond_tenor' label code
--   streak_period: value int — the episodes' trailing window (252)
--   streak_pct: value int — the episodes' band tightness (1)
--   lines_pivot: fragment — the per-(window) FILTER aggregates
--                (panels.ts rfLinesPivotSql)
--   lines_select: fragment — the ln.<field> list (rfLinesSelectSql)
    WITH ln AS MATERIALIZED (
      SELECT l.date,
             MAX(l.yield_pct)       AS yield_pct,
             MAX(l.range_pos_252)   AS range_pos_252,
             MAX(l.dist_high_252_bp) AS dist_high_252_bp,
             MAX(l.dist_low_252_bp)  AS dist_low_252_bp,
             MAX(l.yrsi_30)         AS yrsi_30,
             MAX(l.yrsi_bar_30)     AS yrsi_bar_30,
             MAX(l.recent_high_30)  AS recent_high_30,
             MAX(l.yrsi_25)         AS yrsi_25,
             MAX(l.yrsi_bar_25)     AS yrsi_bar_25,
             MAX(l.recent_high_25)  AS recent_high_25,
             MAX(l.yrsi_6)          AS yrsi_6,
             MAX(l.yrsi_bar_6)      AS yrsi_bar_6,
             MAX(l.recent_high_6)   AS recent_high_6,
             {{lines_pivot}}
      FROM analysis.debt_roof_floor_lines l
      WHERE l.curve = {{code}}::text
        AND l.tenor = {{tenor}}::smallint
      GROUP BY l.date
    )
    SELECT ln.date,
           ln.yield_pct,
           ln.range_pos_252,
           ln.dist_high_252_bp,
           ln.dist_low_252_bp,
           ln.yrsi_30,
           ln.yrsi_bar_30,
           ln.recent_high_30,
           ln.yrsi_25,
           ln.yrsi_bar_25,
           ln.recent_high_25,
           ln.yrsi_6,
           ln.yrsi_bar_6,
           ln.recent_high_6,
           rr.rank_yrsi_30,
           rr.rank_yrsi_25,
           rr.rank_yrsi_6,
           EXISTS (
             SELECT 1
             FROM analysis.debt_yield_streaks st
             WHERE st.curve = {{code}}::text
               AND st.tenor = {{tenor}}::smallint
               AND st.period = {{streak_period}}::int
               AND st.pct_type = {{streak_pct}}::int
               AND ln.date BETWEEN st.start_date AND st.end_date
               AND st.end_value > st.band_high
           ) AS in_high_streak,
           {{lines_select}}
    FROM ln
    LEFT JOIN analysis.debt_rsi_ranks rr
      ON rr.curve = {{code}}::text
     AND rr.tenor = {{tenor}}::smallint
     AND rr.date = ln.date
    ORDER BY ln.date ASC
