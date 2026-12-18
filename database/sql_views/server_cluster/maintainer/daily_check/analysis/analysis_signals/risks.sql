-- Daily data check — analysis_daily step 24 (analysis.analysis_signals.risks):
-- the risk curves substrate vs ITS OWN SOURCE per (sec_type, risk_type,
-- risk_sub_type), and the dated forecast runs vs the substrate.
--
-- Mirrors server_cluster/maintainer/daily_check/analysis/analysis_signals/
-- valuation.sql: the check-time scope is materialized ONCE in the
-- candidates CTE (important codes + the whole industry / exchange
-- universes the substrate and runs carry) and EVERY scope arm drives its
-- table through a plain (sec_type, code) join against it — never
-- x = c OR EXISTS (...), a shape Postgres cannot flatten (it sweep-reads
-- every row and probes a correlated subplan per row). Set-based
-- month_ends hash aggregates and a pooled hash fold for the stray-date
-- arm (never an anti-join). EVERY CTE is AS MATERIALIZED (2026-12-17):
-- inlined, each multi-reference recomputed the whole aggregate and the
-- composed view exceeded even the 15-min statement budget while every
-- arm standalone read seconds (the valuation check's own whole-view
-- plan trap); materialized, the parts run once — the trend arm ~27 s,
-- the month_ends fold ~10 s, the whole view a few minutes.
--
-- SCOPE MIRRORS THE PIPELINE'S: --codes important — for index / etf /
-- stock the curated importance_rank <= 1 codes of stats.sec_importance_ranks
-- WITH a close row in the sec_type's base stats table; industry has no
-- importance ranks and is checked whole.
--
-- THE RULES (the check mirrors the rules registry's split, 2026-12-12 /
-- 2026-12-13 — THE CURVE GRAIN IS THE RULE GRAIN: analysis_signals.risk
-- keys its rows by (code, sec_type, date, risk_type, risk_sub_type),
-- one curve per rule): the EQUITY scopes (0 etf / 1 index / 2 stock)
-- and — user-directed "update for industry as well" — industry (3)
-- carry risk type 1 roof_floor_gap off the ONE ma-spread roof/floor
-- lines source, at EACH RULE'S OWN period: sub_types 6..9 the
-- range-position day ranges range_position_60d / range_position_120d /
-- range_position_252d / range_position_504d at 60 / 120 / 252 / 504
-- (2026-12-13, user-directed "for Roof/Floor Gaps · range position,
-- also split to 60d, 120d, 252d and 504d to map Roof/Floor Gaps ·
-- slope" — the single-window range_position = code 1 retired with the
-- split) and sub_types 2..5 the slope day ranges slope_60d /
-- slope_120d / slope_252d / slope_504d at 60 / 120 / 252 / 504
-- (2026-12-12, user-directed "under the Roof/Floor Gaps implement
-- another sub type for slope, keep the current range position" then
-- "the since extreme should have multiple days, e.g., 60d, 120d, 252d,
-- 2y, etc, should build as in diff sub type rules per day range"; the
-- (sub, period) VALUES lists mirror config.POSITION_RULES /
-- config.SLOPE_RULES, kept in sync by hand); the equity frontier is
-- per IMPORTANT code, the industry one per code of the table's own
-- sec_type-3 universe (no importance ranks; the nightly industry
-- scope runs whole, so a covered-but-never-built industry is a
-- finding). Industry (3) carries risk_type 0 margin / sub_type 0
-- balance on its per-member-NORMALIZED curve, its frontier the
-- *_norm sides summed > 0 on STABLE dates — and so does the EXCHANGE
-- scope (6), back 2026-12-12 (user-directed "for analysis signals
-- risk margin, only industry and exchange are included, remove other
-- scopes"): the venue's OFFICIAL market-wide rz_balance total off
-- analysis.exchange_margin_summary, usable on non-null curve days
-- only (the venue totals carry no contributing-membership — no
-- member-change arm; the Margin Trends exchange EMA6 walk's
-- admission) — and the SAME exchange scope carries the margin type's
-- MARKET-WIDE MEAN curve (sub_type 1 exchange_mean, code 'MEAN';
-- 2026-12-17, user-directed "add mean value of two exchanges' margin
-- curve in every industry 2nd plot"): its frontier is the dates BOTH
-- venues publish a usable rz_balance, the mean's own admission (a
-- one-venue date states no market reading; a substrate curve, no rule
-- row, never plotted — its consumer is the continuous kernel's
-- market-wide risk dim). The EQUITY scopes left the margin type (user-directed
-- 2026-12-12 "add for all etf/index/stock the Roof/Floor Gaps as a
-- new risk rule") — their stale built rows are not findings. A
-- computed row is ABSENT where the level is undefined (a flat window,
-- max = min — every roof/floor sub type drops it); the retired
-- 2026-12-12 roof_floor_gap_risk verdict experiment's rows were
-- purged with its revert, so only codes the pipeline NEVER filled
-- report. The TREND type (2, 2026-12-16) rides the EQUITY scopes
-- (sub_type 10 leg_monotone): its frontier is the last TREND-LEG day
-- (age >= 3 of a consecutive same-state rise/fall run of
-- analysis.trend_days WITH a close — the pipeline's admission) per
-- IMPORTANT code; trend holds no industry rows.
--
-- Serves analysis.analysis_signals.risks (DailyDataCheckJob,
-- server_cluster/maintainer/daily_check.py — zero rows = loaded; one
-- row per stale code / risk type).
-- args: none
WITH important AS MATERIALIZED (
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
candidates AS MATERIALIZED (
    -- THE CHECK-TIME SCOPE, built FIRST and joined by every scope arm
    -- below (materialized once): the important codes above + the WHOLE
    -- industry (sec_type 3) universe the substrate and the runs carry —
    -- it holds no importance ranks and is checked whole, exactly the
    -- admission the arms' former x = c OR EXISTS (important ...)
    -- predicates had. Each leg is derived at check time from the very
    -- table whose admission it serves, never a stored list. UNION
    -- (dedup), not ALL: the legs overlap (an industry code lives in the
    -- substrate and the runs alike) and a duplicated candidate row would
    -- multiply every join it appears in.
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
source AS MATERIALIZED (
    -- risk_type 1 (roof_floor_gap): the ma-spread roof/floor lines'
    -- frontier per code, at EACH RULE'S OWN period — sub_types 6..9
    -- the range-position day ranges at 60 / 120 / 252 / 504
    -- (2026-12-13, the split that mapped the slope family's windows;
    -- the single-window range_position = code 1 retired) and
    -- sub_types 2..5 the slope day ranges at 60 / 120 / 252 / 504
    -- (2026-12-12, user-directed "the since extreme should have
    -- multiple days ... diff sub type rules per day range"; the
    -- (sub, period) VALUES lists mirror config.POSITION_RULES /
    -- config.SLOPE_RULES, kept in sync by hand) — one arm per scope
    -- group: the IMPORTANT equity codes and the ma-spread table's
    -- own sec_type-3 industry universe (2026-12-12, user-directed
    -- "update for industry as well": industry holds no importance
    -- ranks and the nightly scope runs whole, so a
    -- covered-but-never-built industry is a finding; the frontier arm
    -- spans the universe directly, never just the substrate's own
    -- codes — that would hide a code the pipeline dropped). A code
    -- the table does not cover at a period has no frontier row there,
    -- hence no finding.
    SELECT i.sec_type, s.code, 1::smallint AS risk_type,
           w.risk_sub_type, MAX(s.date) AS frontier_date
    FROM important i
    JOIN analysis.mov_ave_spreads_roof_and_floor_lines s
      ON s.code = i.code AND s.sec_type = i.sec_type
    JOIN (VALUES (6, 60), (7, 120), (8, 252), (9, 504),
                 (2, 60), (3, 120), (4, 252), (5, 504)
         ) AS w(risk_sub_type, period) ON TRUE
    WHERE s.period = w.period
    GROUP BY i.sec_type, s.code, w.risk_sub_type
    UNION ALL
    SELECT 3::smallint AS sec_type, s.code, 1::smallint AS risk_type,
           w.risk_sub_type, MAX(s.date) AS frontier_date
    FROM analysis.mov_ave_spreads_roof_and_floor_lines s
    JOIN (VALUES (6, 60), (7, 120), (8, 252), (9, 504),
                 (2, 60), (3, 120), (4, 252), (5, 504)
         ) AS w(risk_sub_type, period) ON TRUE
    WHERE s.sec_type = 3
      AND s.period = w.period
    GROUP BY s.code, w.risk_sub_type
    UNION ALL
    -- risk_type 0 (margin) / sub_type 0 (balance) on industry ONLY
    -- (2026-12-12: the equity scopes left the margin type for
    -- roof_floor_gap; the EXCHANGE scope is the arm below): the
    -- industry scope's own margin source frontier — the per-member-
    -- NORMALIZED STOCK balance (2026-12-12 user-directed "for
    -- industry, let use stock margin, not etf" — the ETF side stays
    -- out), on its STABLE dates only (2026-12-12
    -- user-directed "use ema6 margin rather than pure margin" — the
    -- Margin Trends ema6 construction: a member-change day (the STOCK
    -- side's member count differs from the previous date's) and a
    -- null-curve day produce NO risk row, so the frontier skips them
    -- too; the flag is computed in an inner SELECT — window functions
    -- are not allowed in WHERE)
    SELECT 3::smallint AS sec_type, f.industry_id AS code,
           0::smallint AS risk_type, 0::smallint AS risk_sub_type,
           MAX(f.date) AS frontier_date
    FROM (
        SELECT m.*,
               (NOT COALESCE(m.stock_members
                             = LAG(m.stock_members)
                               OVER (PARTITION BY m.industry_id
                                     ORDER BY m.date), TRUE))
                   AS member_changed
        FROM (
            SELECT s.industry_id, s.date,
                   NULLIF(s.stock_margin_balance_norm, 0)
                       AS curve_bal,
                   COALESCE(ROUND(s.stock_margin_balance
                                  / NULLIF(s.stock_margin_balance_norm, 0)),
                            0)::int AS stock_members
            FROM analysis.margin_industry_stats s
        ) m
    ) f
    WHERE f.curve_bal IS NOT NULL
      AND NOT f.member_changed
    GROUP BY f.industry_id
    UNION ALL
    -- risk_type 0 (margin) / sub_type 0 (balance) on the EXCHANGE
    -- scope (6) — 2026-12-12, user-directed "for analysis signals
    -- risk margin, only industry and exchange are included, remove
    -- other scopes" (the scope back the same day it narrowed): the
    -- venue's OFFICIAL market-wide rz_balance frontier, usable on
    -- non-null curve days only (no contributing-membership — no
    -- member-change arm). The exchange scope is checked whole (two
    -- venues, no importance ranks — the industry precedent).
    SELECT 6::smallint AS sec_type, e.exchange AS code,
           0::smallint AS risk_type, 0::smallint AS risk_sub_type,
           MAX(e.date) AS frontier_date
    FROM analysis.exchange_margin_summary e
    WHERE e.rz_balance IS NOT NULL
    GROUP BY e.exchange
    UNION ALL
    -- risk_type 0 (margin) / sub_type 1 (exchange_mean) — 2026-12-17,
    -- user-directed "add mean value of two exchanges' margin curve in
    -- every industry 2nd plot": the MARKET-WIDE MEAN curve's frontier —
    -- the dates BOTH venues publish a usable rz_balance (a one-venue
    -- date states no market reading), ONE series at the exchange
    -- scope's 'MEAN' code (the venues are its DERIVERS; a substrate
    -- curve, no rule row, never plotted — its consumer is the
    -- continuous kernel's market-wide risk dim). Checked whole, like
    -- its venue arms.
    SELECT 6::smallint AS sec_type, 'MEAN'::text AS code,
           0::smallint AS risk_type, 1::smallint AS risk_sub_type,
           MAX(j.date) AS frontier_date
    FROM (
        SELECT s.date
        FROM analysis.exchange_margin_summary s
        WHERE s.exchange = 'SS' AND s.rz_balance IS NOT NULL
        INTERSECT
        SELECT z.date
        FROM analysis.exchange_margin_summary z
        WHERE z.exchange = 'SZ' AND z.rz_balance IS NOT NULL
    ) j
    UNION ALL
    -- risk_type 2 (trend) / sub_type 10 (leg_monotone) — 2026-12-16:
    -- the IMPORTANT equity codes' trend-leg frontier — the last day
    -- sitting at age >= 3 within a consecutive same-state rise/fall
    -- run of analysis.trend_days WITH a close in the sec_type's base
    -- stats table (the leg-day admission the pipeline writes rows on;
    -- the run id is the rn_all − rn_state ordinal trick, so a weekend
    -- gap does not break a run; one arm per sec_type — each scope's
    -- own close table, never a CASE). Trend holds no industry rows.
    SELECT i.sec_type, g.code, 2::smallint AS risk_type,
           10::smallint AS risk_sub_type, MAX(g.date) AS frontier_date
    FROM important i
    JOIN (
        -- window functions are not allowed in WHERE — the age is
        -- computed in the middle SELECT off the inner layer's run id
        -- (rn_all − rn_state), the missing-keys view's arm shape
        SELECT t.sec_type, t.code, t.date, t.trend,
               row_number() OVER (PARTITION BY t.code, t.trend,
                                  t.rn_all - t.rn_state
                                  ORDER BY t.date) AS age,
               t.has_close
        FROM (
            SELECT t.sec_type, t.code, t.date, t.trend,
                   row_number() OVER (PARTITION BY t.code
                                      ORDER BY t.date) AS rn_all,
                   row_number() OVER (PARTITION BY t.code, t.trend
                                      ORDER BY t.date) AS rn_state,
                   (b.code IS NOT NULL) AS has_close
            FROM analysis.trend_days t
            LEFT JOIN stats.etf_basic_stats b
                   ON b.code = t.code AND b.date = t.date
            WHERE t.sec_type = 0 AND t.trend IN (2, 3)
        ) t
    ) g
      ON g.sec_type = i.sec_type AND g.code = i.code
    WHERE g.age >= 3 AND g.has_close
    GROUP BY i.sec_type, g.code
    UNION ALL
    SELECT i.sec_type, g.code, 2::smallint AS risk_type,
           10::smallint AS risk_sub_type, MAX(g.date) AS frontier_date
    FROM important i
    JOIN (
        SELECT t.sec_type, t.code, t.date, t.trend,
               row_number() OVER (PARTITION BY t.code, t.trend,
                                  t.rn_all - t.rn_state
                                  ORDER BY t.date) AS age,
               t.has_close
        FROM (
            SELECT t.sec_type, t.code, t.date, t.trend,
                   row_number() OVER (PARTITION BY t.code
                                      ORDER BY t.date) AS rn_all,
                   row_number() OVER (PARTITION BY t.code, t.trend
                                      ORDER BY t.date) AS rn_state,
                   (b.code IS NOT NULL) AS has_close
            FROM analysis.trend_days t
            LEFT JOIN stats.index_basic_stats b
                   ON b.code = t.code AND b.date = t.date
            WHERE t.sec_type = 1 AND t.trend IN (2, 3)
        ) t
    ) g
      ON g.sec_type = i.sec_type AND g.code = i.code
    WHERE g.age >= 3 AND g.has_close
    GROUP BY i.sec_type, g.code
    UNION ALL
    SELECT i.sec_type, g.code, 2::smallint AS risk_type,
           10::smallint AS risk_sub_type, MAX(g.date) AS frontier_date
    FROM important i
    JOIN (
        SELECT t.sec_type, t.code, t.date, t.trend,
               row_number() OVER (PARTITION BY t.code, t.trend,
                                  t.rn_all - t.rn_state
                                  ORDER BY t.date) AS age,
               t.has_close
        FROM (
            SELECT t.sec_type, t.code, t.date, t.trend,
                   row_number() OVER (PARTITION BY t.code
                                      ORDER BY t.date) AS rn_all,
                   row_number() OVER (PARTITION BY t.code, t.trend
                                      ORDER BY t.date) AS rn_state,
                   (b.code IS NOT NULL) AS has_close
            FROM analysis.trend_days t
            LEFT JOIN stats.stock_basic_stats b
                   ON b.code = t.code AND b.date = t.date
            WHERE t.sec_type = 2 AND t.trend IN (2, 3)
        ) t
    ) g
      ON g.sec_type = i.sec_type AND g.code = i.code
    WHERE g.age >= 3 AND g.has_close
    GROUP BY i.sec_type, g.code
),
built AS MATERIALIZED (
    -- scope-driven via the candidates join (only keys the scope arms
    -- can match are kept — source ⊆ candidates — so the findings are
    -- unchanged); at the RULE grain (risk_type + risk_sub_type)
    SELECT v.sec_type, v.code, v.risk_type, v.risk_sub_type,
           MAX(v.date) AS latest_date
    FROM analysis_signals.risk v
    JOIN candidates s
      ON s.sec_type = v.sec_type AND s.code = v.code
    GROUP BY v.sec_type, v.code, v.risk_type, v.risk_sub_type
),
newest_month AS MATERIALIZED (
    -- scope via the candidates join — the industry codes are admitted
    -- whole, exactly as the former OR-EXISTS admission did
    SELECT v.sec_type, v.risk_type, v.risk_sub_type, v.code,
           max(date_trunc('month', v.date)) AS newest_month
    FROM analysis_signals.risk v
    JOIN candidates n
      ON n.sec_type = v.sec_type AND n.code = v.code
    GROUP BY v.sec_type, v.risk_type, v.risk_sub_type, v.code
),
month_ends AS MATERIALIZED (
    SELECT m.sec_type, m.risk_type, m.risk_sub_type, m.code, m.month_end
    FROM (
        SELECT v.sec_type, v.risk_type, v.risk_sub_type, v.code,
               date_trunc('month', v.date) AS month,
               max(v.date)                 AS month_end
        FROM analysis_signals.risk v
        JOIN newest_month n
          ON n.sec_type = v.sec_type
         AND n.risk_type = v.risk_type
         AND n.risk_sub_type = v.risk_sub_type
         AND n.code = v.code
        GROUP BY v.sec_type, v.risk_type, v.risk_sub_type, v.code,
                 date_trunc('month', v.date)
    ) m
    JOIN newest_month n2
      ON n2.sec_type = m.sec_type
     AND n2.risk_type = m.risk_type
     AND n2.risk_sub_type = m.risk_sub_type
     AND n2.code = m.code
    WHERE m.month < n2.newest_month
)
SELECT
    st.label                AS sec_type,
    rt.label                AS risk_type,
    rst.label               AS risk_sub_type,
    s.code::text            AS code,
    b.latest_date,
    s.frontier_date
FROM source s
LEFT JOIN built b
       ON b.sec_type = s.sec_type AND b.code = s.code
      AND b.risk_type = s.risk_type
      AND b.risk_sub_type = s.risk_sub_type
LEFT JOIN static.label_dim st
       ON st.domain = 'sec_type' AND st.code = s.sec_type
LEFT JOIN static.label_dim rt
       ON rt.domain = 'risk_type' AND rt.code = s.risk_type
LEFT JOIN static.label_dim rst
       ON rst.domain = 'risk_sub_type' AND rst.code = s.risk_sub_type
WHERE b.latest_date IS NULL OR b.latest_date < s.frontier_date

UNION ALL

-- the FORECAST RUNS vs the substrate, per curve with a completed month end
SELECT
    st.label                AS sec_type,
    rt.label                AS risk_type,
    rst.label               AS risk_sub_type,
    s.code::text            AS code,
    e.latest_date,
    s.frontier_date
FROM (
    SELECT sec_type, risk_type, risk_sub_type, code,
           MAX(month_end) AS frontier_date
    FROM month_ends
    GROUP BY sec_type, risk_type, risk_sub_type, code
) s
LEFT JOIN (
    -- runs scope-driven via candidates like every arm
    SELECT p.sec_type, p.risk_type, p.risk_sub_type, p.code,
           MAX(p.date) AS latest_date
    FROM candidates s
    JOIN analysis_signals.risk_performance p
      ON p.sec_type = s.sec_type AND p.code = s.code
    GROUP BY p.sec_type, p.risk_type, p.risk_sub_type, p.code
) e
  ON e.sec_type = s.sec_type
 AND e.risk_type = s.risk_type
 AND e.risk_sub_type = s.risk_sub_type
 AND e.code = s.code
LEFT JOIN static.label_dim st
       ON st.domain = 'sec_type' AND st.code = s.sec_type
LEFT JOIN static.label_dim rt
       ON rt.domain = 'risk_type' AND rt.code = s.risk_type
LEFT JOIN static.label_dim rst
       ON rst.domain = 'risk_sub_type' AND rst.code = s.risk_sub_type
WHERE e.code IS NULL OR e.latest_date < s.frontier_date

UNION ALL

-- stray run dates: pooled hash fold (never an anti-join)
SELECT
    st.label                AS sec_type,
    rt.label                AS risk_type,
    rst.label               AS risk_sub_type,
    k.code::text            AS code,
    k.date                  AS latest_date,
    NULL::date              AS frontier_date
FROM (
    SELECT u.sec_type, u.risk_type, u.risk_sub_type, u.code, u.date
    FROM (
        SELECT 0 AS from_runs, p.sec_type, p.risk_type, p.risk_sub_type,
               p.code, p.date
        FROM candidates s
        JOIN analysis_signals.risk_performance p
          ON p.sec_type = s.sec_type AND p.code = s.code
        UNION ALL
        SELECT 1 AS from_runs, m.sec_type, m.risk_type, m.risk_sub_type,
               m.code, m.month_end
        FROM month_ends m
    ) u
    GROUP BY u.sec_type, u.risk_type, u.risk_sub_type, u.code, u.date
    HAVING bool_or(u.from_runs = 0) AND NOT bool_or(u.from_runs = 1)
) k
LEFT JOIN static.label_dim st
       ON st.domain = 'sec_type' AND st.code = k.sec_type
LEFT JOIN static.label_dim rt
       ON rt.domain = 'risk_type' AND rt.code = k.risk_type
LEFT JOIN static.label_dim rst
       ON rst.domain = 'risk_sub_type' AND rst.code = k.risk_sub_type;
