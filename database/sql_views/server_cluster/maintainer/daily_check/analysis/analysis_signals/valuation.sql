-- Daily data check — analysis_daily step 22 (analysis.analysis_signals.valuation): the
-- valuation curves substrate vs ITS OWN SOURCE per code, and the dated
-- forecast runs vs the substrate.
--
-- EQUITY (valuation types 0 pe + 3 pe_ratio + 4 equity_bond_premium):
-- per (sec_type, code, valuation_type), the target's own frontier vs ITS
-- type's source's — analysis.pe's newest dated PE (type 0) /
-- analysis.pe_ratio's newest dated ratio (type 3; weekly-cadenced by the
-- benchmark leg, so its frontier is its own, never the PE's) / the
-- pe ⋈ treasury join's newest dated row (type 4 — the premium exists
-- where BOTH the PE and the risk-free leg cb_10y publish, so the
-- treasury leg gates its frontier) for that code. A row exists
-- wherever the LEVEL is defined (the level rule's valuation curve is
-- the source level itself; the trailing rank may be NULL inside the
-- warm-up head), so EVERY in-scope code's newest valuation row of the
-- type must BE its newest source row: zero slack — the substrate runs
-- in the SAME nightly chain, after analysis.pe / analysis.pe_ratio (the
-- pe_and_dividends steps), so any gap means the valuation pass did not
-- extend the code.
--
-- THE DATED FORECAST RUNS (analysis_signals.valuation_performance — a run stands
-- on each MONTH END of the curve and forecasts the high / low of each
-- TARGET curve — the rule's own curve and, since 2026-12-07, the
-- security's UNDERLYING movement curve — over the next 1y / 2y / 3y /
-- 5y rows; 2026-12-06 / 07): EVERY month end is a run and the evaluation
-- step re-measures every month end on EVERY run. So per (sec_type,
-- valuation_type, code) with a COMPLETED month end — the last row of the
-- newest month that has a row after it (the still-open month is not a
-- month end until the next month's first row lands) — the curve MUST
-- hold runs and its newest run date must equal that month end: zero
-- slack, the step runs right behind the substrate in the same pipeline
-- run. A curve with a completed month end and NO run at all (a NULL
-- latest_date below) is the step having skipped it — the former "no
-- snapshot yet" carve-out (no matured entry on a side) is gone with the
-- zone-entry statistics (2026-12-07). Both TARGETS share the curve's
-- date grid, so the newest-run-date check reads the per-curve MAX over
-- targets. AND every run date must BE a completed month end of its
-- curve: a curve's run set is a pure function of its curve (the
-- evaluation step drops the rows of a date a backfilled month-end hole
-- moved), so a stray date means the step did not run behind a late
-- source row.
--
-- SCOPE MIRRORS THE PIPELINE'S: the nightly passes --codes important
-- (user-directed 2026-12-06 "only compute important codes for
-- valuation") — for index / etf / stock the curated importance_rank <= 1
-- codes of stats.sec_importance_ranks WITH a close row in the sec_type's
-- base stats table (exactly the CodeScope 'important' definition,
-- database/sql_views/_common/code_scope/sec_type_important.sql — never
-- a stored list). Industry carries no importance ranks, so the scope
-- word reads as its whole (small) universe and every industry code is
-- checked; the same holds for the debt curves (sec_type 4). A code
-- OUTSIDE the scope is not computed nightly (it is computed on demand
-- by the page's ad-hoc run button) and is not checked.
--
-- The check-time scope is materialized ONCE in the candidates CTE and
-- EVERY scope arm drives its table through a plain (sec_type, code)
-- join against it — never x = c OR EXISTS (important ...), a shape
-- Postgres cannot flatten into a semi-join: it must sweep-read every
-- row of the table and probe a correlated subplan per row (the
-- substrate arm alone measured 40.2 s that way). Each non-important
-- candidates leg is pinned to the sec_types whose codes the arms admit
-- whole, so candidates is EXACTLY the union of those arms' admissions.
--
-- DEBT (valuation types 1 / 2 / 5): the ChinaBond series publish on
-- common curve dates, so a date-grain frontier suffices — the target's
-- newest date per valuation type vs the source's newest published date
-- (stats.debt_credit_curve's newest dated spread / stats.debt_treasury's
-- newest date; the OMO policy step is defined at the frontier; the
-- reverse premium's frontier is the treasury ⋈ benchmark-PE join — the
-- newest date both the 10Y yield and the SSE Composite's PE publish).
--
-- ZERO slack by design: the service carries NO orchestration pre-check
-- (it keeps the calendar-daily rule and runs every chain), because its
-- sources have mixed cadence — a session-presence probe would skip a
-- night that still owes weekly-sourced index / industry keys.
-- Serves analysis.analysis_signals.valuation (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per stale code / valuation type).
-- args: none
WITH important AS (
    -- the pipeline's --codes important scope, resolved at check time
    SELECT r.sec_type, r.code
    FROM stats.sec_importance_ranks r
    WHERE r.importance_rank <= 1
      AND r.sec_type IN (0, 1, 2)
      AND (
            (r.sec_type = 0 AND EXISTS (
                SELECT 1 FROM stats.etf_basic_stats b
                WHERE b.code = r.code AND b.close IS NOT NULL))
         OR (r.sec_type = 1 AND EXISTS (
                SELECT 1 FROM stats.index_basic_stats b
                WHERE b.code = r.code AND b.close IS NOT NULL))
         OR (r.sec_type = 2 AND EXISTS (
                SELECT 1 FROM stats.stock_basic_stats b
                WHERE b.code = r.code AND b.close IS NOT NULL))
          )
),
candidates AS (
    -- THE CHECK-TIME SCOPE, built FIRST and joined by every scope arm
    -- below (materialized once): the important codes above + the WHOLE
    -- industry (sec_type 3) universe each source / substrate carries +
    -- the debt curves (sec_type 4, no importance ranks) — exactly the
    -- admission the arms' former x = c OR EXISTS (important ...)
    -- predicates had. Each leg is derived at check time from the very
    -- table whose admission it serves, never a stored list. UNION
    -- (dedup), not ALL: the legs overlap (an industry code lives in
    -- pe, pe_ratio, the substrate and the runs alike) and a duplicated
    -- candidate row would multiply every join it appears in.
    SELECT i.sec_type, i.code FROM important i
    UNION
    SELECT 3 AS sec_type, c.code
    FROM analysis.pe c
    WHERE c.sec_type = 3
    GROUP BY c.code
    UNION
    SELECT 3 AS sec_type, c.code
    FROM analysis.pe_ratio c
    WHERE c.sec_type = 3
    GROUP BY c.code
    UNION
    SELECT v.sec_type, v.code
    FROM analysis_signals.valuation v
    WHERE v.sec_type IN (3, 4)
    GROUP BY v.sec_type, v.code
    UNION
    SELECT p.sec_type, p.code
    FROM analysis_signals.valuation_performance p
    WHERE p.sec_type IN (3, 4)
    GROUP BY p.sec_type, p.code
),
source AS (
    -- each EQUITY type's own source frontier: analysis.pe keys for
    -- type 0, analysis.pe_ratio keys for type 3 (all arms scope-
    -- filtered identically — driven through (sec_type, code) by the
    -- candidates CTE)
    SELECT s.sec_type, s.code, 0 AS valuation_type, MAX(p.date) AS frontier_date
    FROM candidates s
    JOIN analysis.pe p
      ON p.sec_type = s.sec_type AND p.code = s.code
    WHERE p.pe IS NOT NULL
    GROUP BY s.sec_type, s.code
    UNION ALL
    SELECT s.sec_type, s.code, 3 AS valuation_type, MAX(p.date) AS frontier_date
    FROM candidates s
    JOIN analysis.pe_ratio p
      ON p.sec_type = s.sec_type AND p.code = s.code
    WHERE p.pe_ratio IS NOT NULL
    GROUP BY s.sec_type, s.code
    UNION ALL
    -- type 4 equity_bond_premium: the premium exists where BOTH the PE
    -- and the risk-free leg publish — the join IS the source (the
    -- benchmark column mirrors the Python config's ERP_TREASURY_COL;
    -- keep in step)
    SELECT s.sec_type, s.code, 4 AS valuation_type, MAX(p.date) AS frontier_date
    FROM candidates s
    JOIN analysis.pe p
      ON p.sec_type = s.sec_type AND p.code = s.code
    JOIN stats.debt_treasury t ON t.date = p.date
    WHERE p.pe IS NOT NULL
      AND t.cb_10y IS NOT NULL
    GROUP BY s.sec_type, s.code
),
built AS (
    SELECT v.sec_type, v.code, v.valuation_type, MAX(v.date) AS latest_date
    FROM analysis_signals.valuation v
    WHERE v.valuation_type IN (0, 3, 4)
    GROUP BY v.sec_type, v.code, v.valuation_type
),
newest_month AS (
    -- each IN-SCOPE curve's newest month that has a row (scope via the
    -- candidates join — industry and the debt curves are admitted
    -- whole, exactly as the former OR-EXISTS admission did)
    SELECT v.sec_type, v.valuation_type, v.code,
           max(date_trunc('month', v.date)) AS newest_month
    FROM analysis_signals.valuation v
    JOIN candidates n
      ON n.sec_type = v.sec_type AND n.code = v.code
    GROUP BY v.sec_type, v.valuation_type, v.code
),
month_ends AS (
    -- every COMPLETED month end of each in-scope curve: the last row of
    -- each month that has a later month (a month is completed once a
    -- later month starts; the still-open newest month has none). The
    -- join onto newest_month IS the scope. SET-BASED on purpose
    -- (2026-12-07): the per-row correlated lookups this view used ran
    -- three index probes per run row and cost minutes
    SELECT m.sec_type, m.valuation_type, m.code, m.month_end
    FROM (
        SELECT v.sec_type, v.valuation_type, v.code,
               date_trunc('month', v.date) AS month,
               max(v.date)                 AS month_end
        FROM analysis_signals.valuation v
        JOIN newest_month n
          ON n.sec_type = v.sec_type
         AND n.valuation_type = v.valuation_type
         AND n.code = v.code
        GROUP BY v.sec_type, v.valuation_type, v.code,
                 date_trunc('month', v.date)
    ) m
    JOIN newest_month n2
      ON n2.sec_type = m.sec_type
     AND n2.valuation_type = m.valuation_type
     AND n2.code = m.code
    WHERE m.month < n2.newest_month
)
SELECT
    st.label                AS sec_type,
    vt.label                AS valuation_type,
    s.code::text            AS code,
    b.latest_date,
    s.frontier_date
FROM source s
LEFT JOIN built b
       ON b.sec_type = s.sec_type AND b.code = s.code
      AND b.valuation_type = s.valuation_type
LEFT JOIN static.label_dim st
       ON st.domain = 'sec_type' AND st.code = s.sec_type
LEFT JOIN static.label_dim vt
       ON vt.domain = 'valuation_type' AND vt.code = s.valuation_type
WHERE b.latest_date IS NULL OR b.latest_date < s.frontier_date

UNION ALL

SELECT
    dt.label                AS sec_type,
    vt.label                AS valuation_type,
    '(all series)'::text    AS code,
    (SELECT MAX(v.date) FROM analysis_signals.valuation v
      WHERE v.sec_type = 4 AND v.valuation_type = 2)  AS latest_date,
    (SELECT MAX(t.date) FROM stats.debt_treasury t) AS frontier_date
FROM static.label_dim vt
LEFT JOIN static.label_dim dt
       ON dt.domain = 'sec_type' AND dt.code = 4
WHERE vt.domain = 'valuation_type' AND vt.code = 2
  AND (SELECT MAX(v.date) FROM analysis_signals.valuation v
        WHERE v.sec_type = 4 AND v.valuation_type = 2)
      < (SELECT MAX(t.date) FROM stats.debt_treasury t)

UNION ALL

SELECT
    dt.label                AS sec_type,
    vt.label                AS valuation_type,
    '(all series)'::text    AS code,
    (SELECT MAX(v.date) FROM analysis_signals.valuation v
      WHERE v.sec_type = 4 AND v.valuation_type = 1)  AS latest_date,
    (SELECT MAX(c.date) FROM stats.debt_credit_curve c
      WHERE c.spread_pct IS NOT NULL)         AS frontier_date
FROM static.label_dim vt
LEFT JOIN static.label_dim dt
       ON dt.domain = 'sec_type' AND dt.code = 4
WHERE vt.domain = 'valuation_type' AND vt.code = 1
  AND (SELECT MAX(v.date) FROM analysis_signals.valuation v
        WHERE v.sec_type = 4 AND v.valuation_type = 1)
      < (SELECT MAX(c.date) FROM stats.debt_credit_curve c
          WHERE c.spread_pct IS NOT NULL)

UNION ALL

-- the REVERSE premium (type 5): the target's newest date vs the
-- joined source frontier — the newest date BOTH the 10Y treasury yield
-- and the SSE Composite's (000001) PE publish (the benchmark column +
-- code mirror the Python config's ERP_TREASURY_COL /
-- ERP_EQUITY_BENCHMARK_CODE; keep in step)
SELECT
    dt.label                AS sec_type,
    vt.label                AS valuation_type,
    '(all series)'::text    AS code,
    (SELECT MAX(v.date) FROM analysis_signals.valuation v
      WHERE v.sec_type = 4 AND v.valuation_type = 5)  AS latest_date,
    (SELECT MAX(t.date) FROM stats.debt_treasury t
      WHERE t.cb_10y IS NOT NULL
        AND EXISTS (SELECT 1 FROM analysis.pe p
                    WHERE p.sec_type = 1 AND p.code = '000001'
                      AND p.date = t.date AND p.pe IS NOT NULL))
                            AS frontier_date
FROM static.label_dim vt
LEFT JOIN static.label_dim dt
       ON dt.domain = 'sec_type' AND dt.code = 4
WHERE vt.domain = 'valuation_type' AND vt.code = 5
  AND ((SELECT MAX(v.date) FROM analysis_signals.valuation v
        WHERE v.sec_type = 4 AND v.valuation_type = 5) IS NULL
       OR (SELECT MAX(v.date) FROM analysis_signals.valuation v
        WHERE v.sec_type = 4 AND v.valuation_type = 5)
      < (SELECT MAX(t.date) FROM stats.debt_treasury t
          WHERE t.cb_10y IS NOT NULL
            AND EXISTS (SELECT 1 FROM analysis.pe p
                        WHERE p.sec_type = 1 AND p.code = '000001'
                          AND p.date = t.date AND p.pe IS NOT NULL)))

UNION ALL

-- the FORECAST RUNS vs the substrate, per curve with a completed month
-- end: it must hold runs (a NULL latest_date = none at all) and its
-- newest run must be as of its newest COMPLETED month end
SELECT
    st.label                AS sec_type,
    vt.label                AS valuation_type,
    s.code::text            AS code,
    e.latest_date,
    s.frontier_date
FROM (
    -- each curve's newest COMPLETED month end; a curve with a single
    -- month of rows has none — nothing to compare
    SELECT sec_type, valuation_type, code, MAX(month_end) AS frontier_date
    FROM month_ends
    GROUP BY sec_type, valuation_type, code
) s
LEFT JOIN (
    -- LEFT: a curve with a completed month end and NO run row at all
    -- reaches the WHERE as a NULL latest_date (runs scope-driven via
    -- candidates like every arm)
    SELECT p.sec_type, p.valuation_type, p.code, MAX(p.date) AS latest_date
    FROM candidates s
    JOIN analysis_signals.valuation_performance p
      ON p.sec_type = s.sec_type AND p.code = s.code
    GROUP BY p.sec_type, p.valuation_type, p.code
) e
  ON e.sec_type = s.sec_type
 AND e.valuation_type = s.valuation_type
 AND e.code = s.code
LEFT JOIN static.label_dim st
       ON st.domain = 'sec_type' AND st.code = s.sec_type
LEFT JOIN static.label_dim vt
       ON vt.domain = 'valuation_type' AND vt.code = s.valuation_type
WHERE e.code IS NULL OR e.latest_date < s.frontier_date

UNION ALL

-- a run date that is NOT a completed month end of its curve: the curve
-- has no row on it, or a later row of the SAME month (it is not the
-- month's last row), or no later month at all (the still-open month).
-- The scope's run dates and the completed month ends — two key sets on
-- (sec_type, valuation_type, code, date) — are POOLED with a flag and
-- folded by ONE hash aggregate: a key only the runs contribute is a
-- stray (both targets share the curve's date grid, so a stray date is
-- one finding). NO anti-join on purpose (2026-12-07): the planner
-- estimates month_ends at a handful of rows and ran a LEFT JOIN as a
-- merge anti join on sec_type alone — 946M join-filter evaluations, 497s
-- for this arm alone. (A run date is EMPTY — its forecast NULL — only
-- while fewer than one month of rows follows it; that is the
-- definition, not a finding.)
SELECT
    st.label                AS sec_type,
    vt.label                AS valuation_type,
    k.code::text            AS code,
    k.date                  AS latest_date,
    NULL::date              AS frontier_date
FROM (
    SELECT u.sec_type, u.valuation_type, u.code, u.date
    FROM (
        SELECT 0 AS from_runs, p.sec_type, p.valuation_type, p.code, p.date
        FROM candidates s
        JOIN analysis_signals.valuation_performance p
          ON p.sec_type = s.sec_type AND p.code = s.code
        UNION ALL
        SELECT 1 AS from_runs, m.sec_type, m.valuation_type, m.code,
               m.month_end
        FROM month_ends m
    ) u
    GROUP BY u.sec_type, u.valuation_type, u.code, u.date
    HAVING bool_or(u.from_runs = 0) AND NOT bool_or(u.from_runs = 1)
) k
LEFT JOIN static.label_dim st
       ON st.domain = 'sec_type' AND st.code = k.sec_type
LEFT JOIN static.label_dim vt
       ON vt.domain = 'valuation_type' AND vt.code = k.valuation_type;
