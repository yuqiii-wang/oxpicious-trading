-- Daily data check — analysis_daily step 9
-- (analysis.debt_analytics — since 2026-11-29, before
-- analysis_signals): each of the TWELVE tables' max(date) vs its
-- OWN source frontier — the module's fetch templates' sources.
--   equity_premium     vs EVERY index code's analysis.pe (index) dates
--                      that have a treasury row (the pipeline inner-joins
--                      the two) — the pipeline's scope is its passed
--                      --codes argument, the full index universe since
--                      2026-11-29 (no stored list here; the 10 study
--                      indices + the broad-market flagships before)
--   stock_bond_seesaw  vs EVERY index code's stats.index_basic_stats
--                      close dates that have a treasury 10Y row (the
--                      pipeline inner-joins the two)
--                      (both latest_date readings span the whole table:
--                      with the nightly run building every index, a
--                      newer on-demand --code row can only be a row the
--                      nightly pass would have written the same night)
--   curve_pca          vs stats.debt_treasury
--   carry              vs the treasury x repo-fixing dates
--   ncd_policy_spread  vs the 1Y NCD curve dates (credit_curve codes
--                      9/10/11 = ncd_aaa / ncd_aa_plus / ncd_aa, tenor 17
--                      = 1y)
--   cn_us_spread       vs the debt x US-treasury common dates (the inner
--                      join the module itself builds)
--   roof_floor_lines   vs stats.debt_treasury (the roof/floor lines —
--                      since 2026-12-01 also the short-term signal
--                      rule's table — write from each series' FIRST
--                      session)
--   roof_floor_estimates vs stats.debt_treasury (same)
--   policy_bound       vs the treasury frontier (the policy-bound rows
--                      date from each series' own yield dates — the
--                      same frontier the roof/floor and see-saw tables
--                      read; added 2026-12-13 — the slice was missing)
--   seesaw_signal      vs the treasury frontier (the see-saw signal
--                      rows date from each series' own yield dates —
--                      the same frontier the roof/floor tables read;
--                      the driver's own close calendar is a superset
--                      of it)
--   yield_streaks      an EPISODES table (no date column): its
--                      max(end_date) vs the treasury frontier LAGGED 30
--                      calendar days — a session where no series is in a
--                      band break legitimately adds no row, so the strict
--                      0-day frontier would false-alarm (see the row's
--                      comment); alarm = no episode has ended within the
--                      last ~30 days of sessions.
-- A lagging row means the nightly debt-analytics pass stopped writing.
-- STRICT (0-day) except yield_streaks (the 30-day lag above): the pass
-- runs after builds_daily (the debt family) in the same nightly chain,
-- compared at 07:00 the morning after. The equity_premium frontier is
-- the analysis.pe (index) x treasury date — analysis.pe is produced
-- WEEKLY since the 2026-12-17 process split (the weekly
-- analysis.pe_and_dividends.pe process, analysis_weekly tier), so that
-- frontier advances weekly; the STRICT comparison still measures the
-- NIGHTLY pass's own convergence (the premium table must have caught
-- up to whatever pe dates exist).
-- Serves analysis.debt_analytics (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per lagging table).
-- args: none
SELECT *
FROM (
    SELECT 'equity_premium'::text AS code,
           (SELECT MAX(date) FROM analysis.debt_equity_premium) AS latest_date,
           (SELECT MAX(p.date)
              FROM analysis.pe p
              JOIN stats.debt_treasury t ON t.date = p.date
             WHERE p.sec_type = 1 AND p.pe > 0)
               AS frontier_date
    UNION ALL
    SELECT 'stock_bond_seesaw',
           (SELECT MAX(date) FROM analysis.debt_stock_bond_seesaw),
           (SELECT MAX(b.date)
              FROM stats.index_basic_stats b
              JOIN stats.debt_treasury t ON t.date = b.date
             WHERE b.close IS NOT NULL AND t.cb_10y IS NOT NULL)
    UNION ALL
    SELECT 'curve_pca',
           (SELECT MAX(date) FROM analysis.debt_curve_pca),
           (SELECT MAX(date) FROM stats.debt_treasury)
    UNION ALL
    SELECT 'carry',
           (SELECT MAX(date) FROM analysis.debt_carry),
           (SELECT MAX(f.date)
              FROM stats.debt_repo_fixing f
              JOIN stats.debt_treasury t ON t.date = f.date
             WHERE f.fdr_007 IS NOT NULL)
    UNION ALL
    SELECT 'ncd_policy_spread',
           (SELECT MAX(date) FROM analysis.debt_ncd_policy_spread),
           (SELECT MAX(c.date)
              FROM stats.debt_credit_curve c
             WHERE c.credit_curve IN (9, 10, 11) AND c.tenor = 17)
    UNION ALL
    SELECT 'cn_us_spread',
           (SELECT MAX(date) FROM analysis.debt_cn_us_spread),
           (SELECT MAX(t.date)
              FROM stats.debt_treasury t
              JOIN stats.us_treasury u ON u.date = t.date
             WHERE u.us_10y IS NOT NULL AND t.cb_10y IS NOT NULL)
    UNION ALL
    SELECT 'roof_floor_lines',
           (SELECT MAX(date) FROM analysis.debt_roof_floor_lines),
           (SELECT MAX(date) FROM stats.debt_treasury
             WHERE cb_10y IS NOT NULL)
    UNION ALL
    SELECT 'roof_floor_estimates',
           (SELECT MAX(date) FROM analysis.debt_roof_floor_estimates),
           (SELECT MAX(date) FROM stats.debt_treasury
             WHERE cb_10y IS NOT NULL)
    UNION ALL
    SELECT 'rsi_ranks',
           (SELECT MAX(date) FROM analysis.debt_rsi_ranks),
           (SELECT MAX(date) FROM stats.debt_treasury
             WHERE cb_10y IS NOT NULL)
    UNION ALL
    SELECT 'policy_bound',
           (SELECT MAX(date) FROM analysis.debt_policy_bound),
           (SELECT MAX(date) FROM stats.debt_treasury
             WHERE cb_10y IS NOT NULL)
    UNION ALL
    SELECT 'seesaw_signal',
           (SELECT MAX(date) FROM analysis.debt_seesaw_signal),
           (SELECT MAX(date) FROM stats.debt_treasury
             WHERE cb_10y IS NOT NULL)
    UNION ALL
    -- yield_streaks is an EPISODES table (analysis.debt_yield_streaks,
    -- PK curve/tenor/period/pct_type/start_date/end_date): a session
    -- where NO series is in a band break legitimately adds no row, so
    -- a 0-day max(end_date) frontier would false-alarm. The frontier
    -- is therefore the newest treasury session LAGGED 30 calendar
    -- days: alarm only when the table has not seen any episode end
    -- within the last ~30 days of sessions (with ~50 series x 12
    -- combos, someone is out-of-band somewhere almost every session —
    -- a dead pipeline freezes max(end_date) and crosses the lag well
    -- before a month is out).
    SELECT 'yield_streaks',
           (SELECT MAX(end_date) FROM analysis.debt_yield_streaks),
           (SELECT MAX(t.date) - 30
              FROM stats.debt_treasury t
             WHERE t.cb_10y IS NOT NULL)
) t
WHERE t.latest_date IS NULL OR t.latest_date < t.frontier_date
