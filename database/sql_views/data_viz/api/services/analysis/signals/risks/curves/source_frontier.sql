-- Risk CURVES — the source frontier of ONE security for one RULE
-- (risk_type + risk_sub_type — the curve grain IS the rule grain,
-- 2026-12-12; the roof/floor rules each read the ma-spread source at
-- THEIR OWN period, passed as source_window from the rule document's
-- window_days — each range-position rule its config.POSITION_RULES
-- day range, each slope rule its config.SLOPE_RULES day range): the
-- newest date the source published a usable level for this security.
-- Drives the page's ad-hoc AnalysisRunButton freshness check (Build
-- when absent, Update when last_date < source_last_date, hidden when
-- source_last_date is NULL).
--   risk_type 0 (margin, sub_type 0 balance):
--     sec_type 3 industry analysis.margin_industry_stats
--               (the per-member-NORMALIZED STOCK balance alone —
--               2026-12-12, user-directed "for industry, let use stock
--               margin, not etf"; the ETF side stays out). USABLE = a
--               STABLE date (2026-12-12 user-directed "use ema6 margin
--               rather than pure margin" — the Margin Trends ema6
--               construction): the curve non-null AND the STOCK side's
--               ROUND(balance / NULLIF(norm, 0)) member count unchanged
--               vs the previous date (the SAME detection shape as the
--               page's industry views; LAG NULL on the history head
--               COALESces to "unchanged") — a member-change / null-curve
--               day produces no risk row. (The flag is computed in an
--               inner SELECT — window functions are not allowed in
--               WHERE.)
--     sec_type 6 exchange analysis.exchange_margin_summary (the
--               venue's OFFICIAL market-wide rz_balance total;
--               2026-12-12, user-directed "for analysis signals risk
--               margin, only industry and exchange are included,
--               remove other scopes"). USABLE = a non-null curve day
--               only — the venue totals carry no
--               contributing-membership, so there is no member-change
--               arm (the Margin Trends exchange EMA6 walk's
--               admission).
--   risk_type 1 (roof_floor_gap), sub_types 6..9 range_position_60d /
--     range_position_120d / range_position_252d / range_position_504d
--     (2026-12-13, the day-range position rules, mapping the slope
--     family's windows 1:1 — the single-window range_position = code
--     1 retired) + sub_types 2..5 slope_60d / slope_120d /
--     slope_252d / slope_504d (2026-12-12, the day-range slope
--     rules): the ma-spread roof/floor lines table's rows at
--     {{source_window}} (the pipeline's per-rule period)
-- Serves GET /api/analysis/signals/risks/curves (source_last_date)
-- args:
--   sec_type:      value smallint — 0 etf / 1 index / 2 stock /
--                  3 industry / 6 exchange
--   codes:         value text[] — the security's STORED code forms
--   risk_type:     value smallint — 0 margin / 1 roof_floor_gap
--   risk_sub_type: value smallint — 0 balance / 6..9
--                  range_position_60d / range_position_120d /
--                  range_position_252d / range_position_504d / 2..5
--                  slope_60d / slope_120d / slope_252d / slope_504d
--   source_window: value int — the rule's ma-spread period (the rule
--                  document's window_days; unused by the margin arm)
    SELECT MAX(p.date) AS source_last_date
    FROM (
        SELECT f.date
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
        SELECT e.date
        FROM analysis.exchange_margin_summary e
        WHERE {{sec_type}}::smallint = 6
          AND {{risk_type}}::smallint = 0
          AND {{risk_sub_type}}::smallint = 0
          AND e.exchange = ANY({{codes}}::text[])
          AND e.rz_balance IS NOT NULL
        UNION ALL
        SELECT s.date
        FROM analysis.mov_ave_spreads_roof_and_floor_lines s
        WHERE s.sec_type = {{sec_type}}::smallint
          AND {{risk_type}}::smallint = 1
          AND {{risk_sub_type}}::smallint IN (2, 3, 4, 5, 6, 7, 8, 9)
          AND s.code = ANY({{codes}}::text[])
          AND s.period = {{source_window}}::int
    ) p
