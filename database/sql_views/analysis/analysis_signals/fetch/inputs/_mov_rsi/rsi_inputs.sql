-- The mov_rsi (RSI percentile) family's joined long-format input frame:
-- one row per (code, date) with the price (the mov_ave_spread
-- convention), one rsi_{W}days column per RSI window, the day-level
-- tail-episode flags + episode sizes (analysis.trend_episode_days) and
-- the day-level ohlcv-boost axis columns + the turnover-climax amt ratio.
--
-- PER-CODE LATERAL shape (2026-12-09, the rf_break precedent): the old
-- flat `b.code = ANY($1)` shape hash-joined every partner's FULL
-- sec_type slice (plan cost 3.26M, 161.7M estimated join rows for 10
-- codes — monitor.sql_audit 1255df2c, 42.2s avg) and carried a dead
-- `WITH r AS (SELECT * FROM mov_ave_rsi WHERE sec_type = $3)` CTE that
-- re-scanned the whole sec_type's RSI slice per call. Driving the frame
-- PER REQUESTED CODE gives every scan a runtime-pruned `req.code` index
-- range on one hash partition (row-identical md5 A/B, 10 test codes
-- 0.14-0.21s → 0.01s measured; chunks ride _shared.fetch_lateral_input_rows).
-- args:
--   codes: value text[] — the sorted requested codes ($1)
--   since: value date — the lower date bound ($2)
--   rsi_table: fragment — analysis.mov_ave_rsi (the value source)
--   price_expr: fragment — the mov_ave_spread price expression
--   rsi_cols: fragment — the rsi_{W}days::float8 select list
--   flag_cols: fragment — the is_typical_{W}days select list
--   size_cols: fragment — the ep_size_{W}days select list
--   amt_select: fragment — the amt_ratio select expression
--   base_table: fragment — the sec_type's base OHLCV source
--   sec_type_code: fragment — the sec_type smallint literal (join keys)
--   pattern_table: fragment — the ohlc_gaps pattern axis store
--   px_vol_table: fragment — the (vol_state, px_speed) axis store
--   amt_joins: fragment — the amt_ratio join clauses
--   ohl_est_filter: fragment — the OHLC-estimated exclusion predicate
        WITH req(code) AS (
            SELECT unnest({{codes}}::text[])
        )
        SELECT sub.*
        FROM req
        CROSS JOIN LATERAL (
            SELECT b.code,
                   extract(epoch from b.date)::float8 AS date,
                   {{price_expr}}::float8 AS price,
                   {{rsi_cols}},
                   {{flag_cols}},
                   {{size_cols}},
                   g.pattern,
                   p.vol_state::float8 AS vol_state,
                   p.px_speed::float8 AS px_speed,
                   {{amt_select}}
            FROM {{base_table}}
            LEFT JOIN {{rsi_table}} r
                   ON r.sec_type = {{sec_type_code}}
                  AND r.code = req.code AND r.date = b.date
            LEFT JOIN analysis.trend_episode_days ted
                   ON ted.sec_type = {{sec_type_code}}
                  AND ted.code = req.code AND ted.date = b.date
            LEFT JOIN {{pattern_table}} g
                   ON g.sec_type = {{sec_type_code}}
                  AND g.code = req.code AND g.date = b.date
            LEFT JOIN {{px_vol_table}} p
                   ON p.sec_type = {{sec_type_code}}
                  AND p.code = req.code AND p.date = b.date
            {{amt_joins}}
            WHERE b.code = req.code
              AND b.close IS NOT NULL
              AND b.date >= {{since}}
              {{ohl_est_filter}}
            ORDER BY b.date ASC
        ) sub
        ORDER BY sub.code, sub.date ASC
