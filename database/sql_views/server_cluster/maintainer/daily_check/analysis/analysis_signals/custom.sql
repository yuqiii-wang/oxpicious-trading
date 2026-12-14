-- Daily data check — the analysis_daily CUSTOM steps 25/26/27
-- (analysis.analysis_signals.custom): the rules layer's currency per
-- in-scope code, and the fired events' dates against the source bars.
--
-- Mirrors server_cluster/maintainer/daily_check/analysis/analysis_signals/
-- risks.sql's scope-first shape: the check-time scope is materialized
-- ONCE in the candidates CTE and every arm joins its table through a
-- plain (sec_type, code) join against it — never x = c OR EXISTS (...).
--
-- SCOPE MIRRORS THE PIPELINE'S (analysis_daily steps 25/26/27): index
-- (sec_type 1) and ETF (sec_type 0) run the FULL bars universe (no
-- importance ranks — no --codes); stock (sec_type 2) runs the curated
-- importance_rank <= 1 codes (--codes important). THE ADMISSION IS THE
-- FETCH'S OWN: the open_close_gap rule reads the OPEN, so a candidate
-- code must have >=1 row with a close AND an open AND a non-estimated
-- OHLC (COALESCE(is_ohl_estimated, FALSE) = FALSE — the mov_ave_spread
-- OHL_EST_FILTER) — a code whose every bar lacks a usable open yields
-- no rule rows legitimately and is not a finding. Every leg is derived
-- at check time from the very table whose admission it serves, never a
-- stored list. A code OUTSIDE the scope is computed on demand (the
-- Custom page's ad-hoc run button) and is not checked.
--
-- FINDINGS (zero rows = healthy):
--   1. missing rules row — an in-scope code whose bars exist but whose
--      (signal_type 20) rules rows do not (the nightly rewrites every
--      in-scope code; the rules carry BOTH actions).
--   2. stale rules rewrite — a code whose newest rules created_at is
--      dated BEFORE its own newest bar (the pass rewrote it before that
--      bar arrived; per-code exact, holiday-safe — both sides stop on
--      non-trading days).
--   3. signal beyond the source frontier — a fired event dated after
--      the code's newest bar (an event on a date the source never
--      published). The events being SPARSE (a row only where the rule
--      fired) is by design and never a finding — the newest event can
--      sit far behind the frontier.
--
-- Serves analysis/analysis_signals/custom (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per finding).
-- args: none
WITH important AS (
    SELECT r.sec_type, r.code
    FROM stats.sec_importance_ranks r
    WHERE r.importance_rank <= 1
      AND r.sec_type = 2
      AND EXISTS (
            SELECT 1 FROM stats.stock_basic_stats b
            WHERE b.code = r.code AND b.close IS NOT NULL
              AND b.open IS NOT NULL
              AND COALESCE(b.is_ohl_estimated, FALSE) = FALSE)
),
candidates AS (
    -- THE CHECK-TIME SCOPE, built first and joined by every arm below:
    -- index + ETF whole (the nightly scope), stock important-only —
    -- each leg the FETCH's own admission (a real open + non-estimated
    -- OHLC; see the header)
    SELECT 1::smallint AS sec_type, code
    FROM stats.index_basic_stats
    WHERE close IS NOT NULL AND open IS NOT NULL
      AND COALESCE(is_ohl_estimated, FALSE) = FALSE
    GROUP BY code
    UNION
    SELECT 0::smallint AS sec_type, code
    FROM stats.etf_basic_stats
    WHERE close IS NOT NULL AND open IS NOT NULL
      AND COALESCE(is_ohl_estimated, FALSE) = FALSE
    GROUP BY code
    UNION
    SELECT sec_type, code FROM important
),
rules_state AS (
    SELECT r.sec_type, r.code,
           MAX(r.created_at) AS rewritten_at,
           COUNT(DISTINCT r.action) AS n_actions
    FROM analysis_signals.custom_rules r
    JOIN candidates c
      ON c.sec_type = r.sec_type AND c.code = r.code
    WHERE r.signal_type = 20
    GROUP BY r.sec_type, r.code
),
frontier AS (
    -- each sec_type's own OPEN-ABLE bars frontier (the fetch's
    -- admission — a bar without a real open is invisible to the rule),
    -- scope-driven (the index / ETF legs read their whole universes;
    -- the stock leg joins the important candidates first)
    SELECT 1::smallint AS sec_type, b.code, MAX(b.date) AS frontier_date
    FROM stats.index_basic_stats b
    WHERE b.close IS NOT NULL AND b.open IS NOT NULL
      AND COALESCE(b.is_ohl_estimated, FALSE) = FALSE
    GROUP BY b.code
    UNION ALL
    SELECT 0::smallint AS sec_type, b.code, MAX(b.date) AS frontier_date
    FROM stats.etf_basic_stats b
    WHERE b.close IS NOT NULL AND b.open IS NOT NULL
      AND COALESCE(b.is_ohl_estimated, FALSE) = FALSE
    GROUP BY b.code
    UNION ALL
    SELECT 2::smallint AS sec_type, b.code, MAX(b.date) AS frontier_date
    FROM important i
    JOIN stats.stock_basic_stats b ON b.code = i.code
    WHERE b.close IS NOT NULL AND b.open IS NOT NULL
      AND COALESCE(b.is_ohl_estimated, FALSE) = FALSE
    GROUP BY b.code
),
signals_state AS (
    SELECT s.sec_type, s.code, MAX(s.date) AS latest_signal
    FROM analysis_signals.custom_signals s
    JOIN candidates c
      ON c.sec_type = s.sec_type AND c.code = s.code
    WHERE s.signal_type = 20
    GROUP BY s.sec_type, s.code
)
-- arm 1: missing / partial rules rows
SELECT
    st.label               AS sec_type,
    'missing rules row'    AS finding,
    c.code::text           AS code,
    NULL::date             AS latest_date,
    NULL::date             AS frontier_date
FROM candidates c
LEFT JOIN rules_state rs
       ON rs.sec_type = c.sec_type AND rs.code = c.code
JOIN static.label_dim st
  ON st.domain = 'sec_type' AND st.code = c.sec_type
WHERE rs.code IS NULL OR rs.n_actions < 2

UNION ALL

-- arm 2: stale rules rewrite (per code: rewritten before its newest bar)
SELECT
    st.label               AS sec_type,
    'stale rules rewrite'  AS finding,
    rs.code::text          AS code,
    rs.rewritten_at::date  AS latest_date,
    f.frontier_date        AS frontier_date
FROM rules_state rs
JOIN frontier f
  ON f.sec_type = rs.sec_type AND f.code = rs.code
JOIN static.label_dim st
  ON st.domain = 'sec_type' AND st.code = rs.sec_type
WHERE rs.rewritten_at::date < f.frontier_date

UNION ALL

-- arm 3: a fired event beyond the code's bars frontier
SELECT
    st.label                    AS sec_type,
    'signal beyond source frontier' AS finding,
    ss.code::text               AS code,
    ss.latest_signal            AS latest_date,
    f.frontier_date             AS frontier_date
FROM signals_state ss
JOIN frontier f
  ON f.sec_type = ss.sec_type AND f.code = ss.code
JOIN static.label_dim st
  ON st.domain = 'sec_type' AND st.code = ss.sec_type
WHERE ss.latest_signal > f.frontier_date
