-- Daily data check — analysis_daily step 24 (analysis.analysis_signals.risks):
-- the risk curves substrate vs ITS OWN MARGIN SOURCE per code, and the
-- dated forecast runs vs the substrate.
--
-- Mirrors server_cluster/maintainer/daily_check/analysis/analysis_signals/
-- valuation.sql: the check-time scope is materialized ONCE in the
-- candidates CTE (important codes + the whole industry / exchange
-- universes the substrate and runs carry) and EVERY scope arm drives its
-- table through a plain (sec_type, code) join against it — never
-- x = c OR EXISTS (...), a shape Postgres cannot flatten (it sweep-reads
-- every row and probes a correlated subplan per row). Set-based
-- month_ends hash aggregates and a pooled hash fold for the stray-date
-- arm (never an anti-join).
--
-- SCOPE MIRRORS THE PIPELINE'S: --codes important — for index / etf /
-- stock the curated importance_rank <= 1 codes of stats.sec_importance_ranks
-- WITH a close row in the sec_type's base stats table; industry has no
-- importance ranks and is checked whole.
--
-- Serves analysis.analysis_signals.risks (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per stale code / risk type).
-- args: none
WITH important AS (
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
    -- industry (sec_type 3) and exchange (sec_type 6) universes the
    -- substrate and the runs carry — both hold no importance ranks and
    -- are checked whole, exactly the admission the arms' former
    -- x = c OR EXISTS (important ...) predicates had. Each leg is
    -- derived at check time from the very table whose admission it
    -- serves, never a stored list. UNION (dedup), not ALL: the legs
    -- overlap (an industry / exchange code lives in the substrate and
    -- the runs alike) and a duplicated candidate row would multiply
    -- every join it appears in.
    SELECT i.sec_type, i.code FROM important i
    UNION
    SELECT v.sec_type, v.code
    FROM analysis_signals.risk v
    WHERE v.sec_type IN (3, 6)
    GROUP BY v.sec_type, v.code
    UNION
    SELECT p.sec_type, p.code
    FROM analysis_signals.risk_performance p
    WHERE p.sec_type IN (3, 6)
    GROUP BY p.sec_type, p.code
),
source AS (
    -- risk_type 0 (margin): each sec_type's own margin source frontier,
    -- scope-driven (important codes joined first on etf / index / stock;
    -- whole industry universe on industry)
    SELECT 0::smallint AS sec_type, s.code, 0::smallint AS risk_type,
           MAX(s.date) AS frontier_date
    FROM important i
    JOIN stats.etf_liquidity_margin s ON s.code = i.code
    WHERE i.sec_type = 0
      AND s.rz_balance > 0
    GROUP BY s.code
    UNION ALL
    SELECT 1::smallint AS sec_type, s.index_code AS code,
           0::smallint AS risk_type, MAX(s.date) AS frontier_date
    FROM important i
    JOIN analysis.margin_index_series s ON s.index_code = i.code
    WHERE i.sec_type = 1
      AND s.index_margin_balance > 0
    GROUP BY s.index_code
    UNION ALL
    SELECT 2::smallint AS sec_type, s.code, 0::smallint AS risk_type,
           MAX(s.date) AS frontier_date
    FROM important i
    JOIN stats.stock_liquidity_margin s ON s.code = i.code
    WHERE i.sec_type = 2
      AND s.rz_balance > 0
    GROUP BY s.code
    UNION ALL
    SELECT 3::smallint AS sec_type, s.industry_id AS code,
           0::smallint AS risk_type, MAX(s.date) AS frontier_date
    FROM analysis.margin_industry_stats s
    WHERE COALESCE(s.stock_margin_balance, 0)
          + COALESCE(s.etf_margin_balance, 0) > 0
    GROUP BY s.industry_id
    UNION ALL
    -- sec_type 6 exchange (2026-12-09): the venue's official market-wide
    -- totals — the whole (2-code) universe, no importance ranks
    SELECT 6::smallint AS sec_type, s.exchange AS code,
           0::smallint AS risk_type, MAX(s.date) AS frontier_date
    FROM analysis.exchange_margin_summary s
    WHERE s.rz_balance > 0
    GROUP BY s.exchange
),
built AS (
    -- scope-driven via the candidates join (only keys the scope arms
    -- can match are kept — source ⊆ candidates — so the findings are
    -- unchanged)
    SELECT v.sec_type, v.code, v.risk_type, MAX(v.date) AS latest_date
    FROM analysis_signals.risk v
    JOIN candidates s
      ON s.sec_type = v.sec_type AND s.code = v.code
    WHERE v.risk_type = 0
    GROUP BY v.sec_type, v.code, v.risk_type
),
newest_month AS (
    -- scope via the candidates join — industry and the exchange codes
    -- are admitted whole, exactly as the former OR-EXISTS admission did
    SELECT v.sec_type, v.risk_type, v.code,
           max(date_trunc('month', v.date)) AS newest_month
    FROM analysis_signals.risk v
    JOIN candidates n
      ON n.sec_type = v.sec_type AND n.code = v.code
    GROUP BY v.sec_type, v.risk_type, v.code
),
month_ends AS (
    SELECT m.sec_type, m.risk_type, m.code, m.month_end
    FROM (
        SELECT v.sec_type, v.risk_type, v.code,
               date_trunc('month', v.date) AS month,
               max(v.date)                 AS month_end
        FROM analysis_signals.risk v
        JOIN newest_month n
          ON n.sec_type = v.sec_type
         AND n.risk_type = v.risk_type
         AND n.code = v.code
        GROUP BY v.sec_type, v.risk_type, v.code,
                 date_trunc('month', v.date)
    ) m
    JOIN newest_month n2
      ON n2.sec_type = m.sec_type
     AND n2.risk_type = m.risk_type
     AND n2.code = m.code
    WHERE m.month < n2.newest_month
)
SELECT
    st.label                AS sec_type,
    rt.label                AS risk_type,
    s.code::text            AS code,
    b.latest_date,
    s.frontier_date
FROM source s
LEFT JOIN built b
       ON b.sec_type = s.sec_type AND b.code = s.code
      AND b.risk_type = s.risk_type
LEFT JOIN static.label_dim st
       ON st.domain = 'sec_type' AND st.code = s.sec_type
LEFT JOIN static.label_dim rt
       ON rt.domain = 'risk_type' AND rt.code = s.risk_type
WHERE b.latest_date IS NULL OR b.latest_date < s.frontier_date

UNION ALL

-- the FORECAST RUNS vs the substrate, per curve with a completed month end
SELECT
    st.label                AS sec_type,
    rt.label                AS risk_type,
    s.code::text            AS code,
    e.latest_date,
    s.frontier_date
FROM (
    SELECT sec_type, risk_type, code, MAX(month_end) AS frontier_date
    FROM month_ends
    GROUP BY sec_type, risk_type, code
) s
LEFT JOIN (
    -- runs scope-driven via candidates like every arm
    SELECT p.sec_type, p.risk_type, p.code, MAX(p.date) AS latest_date
    FROM candidates s
    JOIN analysis_signals.risk_performance p
      ON p.sec_type = s.sec_type AND p.code = s.code
    GROUP BY p.sec_type, p.risk_type, p.code
) e
  ON e.sec_type = s.sec_type
 AND e.risk_type = s.risk_type
 AND e.code = s.code
LEFT JOIN static.label_dim st
       ON st.domain = 'sec_type' AND st.code = s.sec_type
LEFT JOIN static.label_dim rt
       ON rt.domain = 'risk_type' AND rt.code = s.risk_type
WHERE e.code IS NULL OR e.latest_date < s.frontier_date

UNION ALL

-- stray run dates: pooled hash fold (never an anti-join)
SELECT
    st.label                AS sec_type,
    rt.label                AS risk_type,
    k.code::text            AS code,
    k.date                  AS latest_date,
    NULL::date              AS frontier_date
FROM (
    SELECT u.sec_type, u.risk_type, u.code, u.date
    FROM (
        SELECT 0 AS from_runs, p.sec_type, p.risk_type, p.code, p.date
        FROM candidates s
        JOIN analysis_signals.risk_performance p
          ON p.sec_type = s.sec_type AND p.code = s.code
        UNION ALL
        SELECT 1 AS from_runs, m.sec_type, m.risk_type, m.code, m.month_end
        FROM month_ends m
    ) u
    GROUP BY u.sec_type, u.risk_type, u.code, u.date
    HAVING bool_or(u.from_runs = 0) AND NOT bool_or(u.from_runs = 1)
) k
LEFT JOIN static.label_dim st
       ON st.domain = 'sec_type' AND st.code = k.sec_type
LEFT JOIN static.label_dim rt
       ON rt.domain = 'risk_type' AND rt.code = k.risk_type;
