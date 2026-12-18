-- Risks pipeline (analysis/analysis_signals/risks) — the missing
-- (code, date) keys for ONE RULE (sec_type, risk_type, risk_sub_type —
-- the curve grain IS the rule grain, 2026-12-12): every SOURCE row the
-- target table holds NO risk row for, at the rule's own (risk_type,
-- risk_sub_type). The source per (sec_type, risk_type) is:
--   risk_type 0 margin (sub_type 0 balance):
--     3 industry analysis.margin_industry_stats (the per-member-
--                NORMALIZED STOCK balance alone — 2026-12-12,
--                user-directed "for industry, let use stock margin,
--                not etf": the industry curve reads its stock margin
--                members only, the ETF side stays out; margin's other
--                scope, the venues' official totals, is the exchange
--                arm below). ADMISSION
--                = the step's STABLE dates only (2026-12-12 user-directed
--                "use ema6 margin rather than pure margin" — the Margin
--                Trends ema6 construction): a member-change date (the
--                STOCK side's ROUND(balance / NULLIF(norm, 0)) member
--                count differs from the previous date's — the SAME
--                detection shape as the page's industry views; LAG NULL
--                on the history head COALESces to "unchanged") and a
--                null-curve date (the stock norm NULL) produce NO
--                risk row, so they are not expected keys here either.
--                (The flag is computed in an inner SELECT — window
--                functions are not allowed in WHERE.)
--     6 exchange analysis.exchange_margin_summary (the venue's OFFICIAL
--                market-wide rz_balance total; 2026-12-12, user-directed
--                "for analysis signals risk margin, only industry and
--                exchange are included, remove other scopes" — the
--                margin type back on the exchange scope). ADMISSION =
--                the step's STABLE dates only: a null-curve day (a
--                missing/empty summary export) produces NO risk row;
--                the venue totals carry no contributing-membership, so
--                there is no member-change arm (the Margin Trends
--                exchange EMA6 walk's admission).
--   risk_type 1 roof_floor_gap — sub_types 6..9 range_position_60d /
--     range_position_120d / range_position_252d / range_position_504d
--     (2026-12-13, user-directed "for Roof/Floor Gaps · range
--     position, also split to 60d, 120d, 252d and 504d to map
--     Roof/Floor Gaps · slope" — the single-window range_position =
--     code 1 retired with the split) + sub_types 2..5 slope_60d /
--     slope_120d / slope_252d / slope_504d (2026-12-12, the day-range
--     slope rules, user-directed "the since extreme should have
--     multiple days ... diff sub type rules per day range"): the
--     ma-spread roof/floor lines table's rows at the RULE'S OWN
--     period ({{source_window}} — each position / slope rule its own
--     day range from config.POSITION_RULES / config.SLOPE_RULES; the
--     window arg is passed per rule by the pipeline), sec_types 0 etf
--     / 1 index / 2 stock. NB a computed row is ABSENT where the
--     level is undefined (a flat window, max = min) — the anti-join
--     re-lists those keys every run and the mask merge writes none of
--     them, the range steps' standing trade-off.
--   risk_type 2 trend (2026-12-16) — sub_type 10 leg_monotone: the
--     TREND-LEG days — analysis.trend_days' rows of the sec_type's
--     directional states (2 rise / 3 fall, static.label_dim 'trend')
--     LEFT JOINed to the sec_type's base-stats close (a leg day
--     without a close produces NO risk row — the has_close admission;
--     the close table is the {{close_table}} FRAGMENT, the per-scope
--     base-stats table the caller names), at AGE >= 3 within their
--     consecutive same-state run (a 1-2-day leg is trivially perfect;
--     the run id is the rn_all − rn_state ordinal trick, so a weekend
--     gap does not break a run). sec_types 0 etf / 1 index / 2 stock.
-- Per-key exact detection — a never-built code lands its whole history,
-- a staggered late source row lands with the next pass, and an interior
-- hole is found like any other missing key.
-- Executed by analysis/analysis_signals/risks/incremental.py.
-- args:
--   sec_type:      value smallint — 0 etf / 1 index / 2 stock /
--                  3 industry / 6 exchange
--   risk_type:     value smallint — 0 margin / 1 roof_floor_gap /
--                  2 trend
--   risk_sub_type: value smallint — 0 balance / 6..9
--                  range_position_60d / range_position_120d /
--                  range_position_252d / range_position_504d / 2..5
--                  slope_60d / slope_120d / slope_252d / slope_504d /
--                  10 leg_monotone
--   codes:         value text[] — the run's PASSED code scope
--                  (the exchange_mean arm instead reads its own
--                  storage code from {{mean_code}}; its venue
--                  derivation is self-contained)
--   mean_code:     value text — the market-mean margin curve's
--                  storage code (config.MARGIN_MEAN_CODE; consumed by
--                  the exchange_mean arm only)
--   source_window: value int — the rule's ma-spread period (each
--                  range-position / slope rule its own day range;
--                  unused by the margin / trend arms)
--   close_table:   fragment — the sec_type's base-stats close table
--                  (the trend arm's JOIN target; unused elsewhere)
    SELECT p.code,
           extract(epoch FROM p.date)::float8 AS date_epoch
    FROM (
        -- risk_type 0 (margin) / sub_type 1 (exchange_mean) —
        -- 2026-12-17, user-directed "add mean value of two exchanges'
        -- margin curve in every industry 2nd plot": the MARKET-WIDE
        -- MEAN curve, ONE series stored under the exchange scope's
        -- mean_code arg code (the venues are its DERIVERS). Its source
        -- = the dates BOTH venues publish a usable rz_balance (a
        -- one-venue date states no market reading); self-contained by
        -- construction, so the codes arg (the caller passes the
        -- storage code) carries no arm filter — the venue coverage
        -- gate lives in the driver (a run that does not cover both
        -- venues skips the curve entirely). The venue codes mirror
        -- analysis.exchange_margin_summary's CHECK vocabulary.
        SELECT {{mean_code}}::text AS code, j.date
        FROM (
            SELECT s.date
            FROM analysis.exchange_margin_summary s
            WHERE {{sec_type}}::smallint = 6
              AND {{risk_type}}::smallint = 0
              AND {{risk_sub_type}}::smallint = 1
              AND s.exchange = 'SS'
              AND s.rz_balance IS NOT NULL
            INTERSECT
            SELECT z.date
            FROM analysis.exchange_margin_summary z
            WHERE {{sec_type}}::smallint = 6
              AND {{risk_type}}::smallint = 0
              AND {{risk_sub_type}}::smallint = 1
              AND z.exchange = 'SZ'
              AND z.rz_balance IS NOT NULL
        ) j
        UNION ALL
        SELECT f.industry_id AS code, f.date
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
                WHERE {{sec_type}}::smallint = 3
                  AND {{risk_type}}::smallint = 0
                  AND {{risk_sub_type}}::smallint = 0
                  AND s.industry_id = ANY({{codes}}::text[])
            ) m
        ) f
        WHERE f.curve_bal IS NOT NULL
          AND NOT f.member_changed
        UNION ALL
        SELECT e.exchange AS code, e.date
        FROM analysis.exchange_margin_summary e
        WHERE {{sec_type}}::smallint = 6
          AND {{risk_type}}::smallint = 0
          AND {{risk_sub_type}}::smallint = 0
          AND e.exchange = ANY({{codes}}::text[])
          AND e.rz_balance IS NOT NULL
    UNION ALL
    SELECT s.code, s.date
    FROM analysis.mov_ave_spreads_roof_and_floor_lines s
    WHERE s.sec_type = {{sec_type}}::smallint
      AND {{risk_type}}::smallint = 1
      AND {{risk_sub_type}}::smallint IN (2, 3, 4, 5, 6, 7, 8, 9)
      AND s.code = ANY({{codes}}::text[])
      AND s.period = {{source_window}}::int
    UNION ALL
    -- risk_type 2 (trend) / sub_type 10 (leg_monotone): the trend-leg
    -- days at age >= 3 with a close (see the header's admission note;
    -- window functions are not allowed in WHERE — the age is computed
    -- in the inner SELECT)
    SELECT g.code, g.date
    FROM (
        SELECT t.code, t.date, t.trend,
               row_number() OVER (PARTITION BY t.code, t.trend,
                                  t.rn_all - t.rn_state
                                  ORDER BY t.date) AS age,
               t.has_close
        FROM (
            SELECT t.code, t.date, t.trend,
                   row_number() OVER (PARTITION BY t.code
                                      ORDER BY t.date) AS rn_all,
                   row_number() OVER (PARTITION BY t.code, t.trend
                                      ORDER BY t.date) AS rn_state,
                   (b.code IS NOT NULL) AS has_close
            FROM analysis.trend_days t
            LEFT JOIN {{close_table}} b
                   ON b.code = t.code AND b.date = t.date
            WHERE t.sec_type = {{sec_type}}::smallint
              AND {{risk_type}}::smallint = 2
              AND {{risk_sub_type}}::smallint = 10
              AND t.trend IN (2, 3)  -- rise / fall (label_dim 'trend')
              AND t.code = ANY({{codes}}::text[])
        ) t
    ) g
    WHERE g.age >= 3
      AND g.has_close
    ) p
    WHERE NOT EXISTS (
        SELECT 1 FROM analysis_signals.risk r
        WHERE r.sec_type = {{sec_type}}
          AND r.code     = p.code
          AND r.date     = p.date
          AND r.risk_type = {{risk_type}}
          AND r.risk_sub_type = {{risk_sub_type}})
    ORDER BY p.code, p.date
