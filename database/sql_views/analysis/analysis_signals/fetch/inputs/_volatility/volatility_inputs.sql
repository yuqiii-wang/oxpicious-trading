-- The volatility family's joined long-format input frame — the base
-- OHLCV frame with the realized-vol panel (analysis.volatility) LEFT
-- JOINed per (sec_type, code, date; the two trigger axes hv_20 /
-- ewma_vol, NULL where the panel has no row) + the day-0 ohlcv-boost
-- axis columns + the turnover-climax amt ratio. The adaptive tail
-- BARS compute in-engine per code (the mov_rsi convention — never a
-- fixed level).
--
-- PER-CODE LATERAL shape (2026-12-09, the rf_break precedent): the old
-- flat `b.code = ANY($1)` shape hash-joined every partner's FULL
-- sec_type slice (monitor.sql_audit e12b2543 — 13.7s avg on the index
-- frame); per requested code every scan is one runtime-pruned index
-- range on one hash partition (row-identical md5 A/B, 2026-12-09;
-- chunks ride _shared.fetch_lateral_input_rows).
-- args:
--   codes: value text[] — the sorted requested codes ($1)
--   price_expr: fragment — the mov_ave_spread price expression
--   base_table: fragment — the sec_type's base OHLCV source
--   vol_table: fragment — analysis.volatility
--   sec_type_code: fragment — the sec_type smallint literal (join keys)
--   pattern_table: fragment — the ohlc_gaps pattern axis store
--   px_vol_table: fragment — the (vol_state, px_speed) axis store
--   amt_select: fragment — the amt_ratio select expression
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
                   v.hv_20::float8,
                   v.ewma_vol::float8,
                   g.pattern,
                   p.vol_state::float8 AS vol_state,
                   p.px_speed::float8 AS px_speed,
                   {{amt_select}}
            FROM {{base_table}}
            LEFT JOIN {{vol_table}} v
                   ON v.sec_type = {{sec_type_code}}
                  AND v.code = req.code AND v.date = b.date
            LEFT JOIN {{pattern_table}} g
                   ON g.sec_type = {{sec_type_code}}
                  AND g.code = req.code AND g.date = b.date
            LEFT JOIN {{px_vol_table}} p
                   ON p.sec_type = {{sec_type_code}}
                  AND p.code = req.code AND p.date = b.date
            {{amt_joins}}
            WHERE b.code = req.code
              AND b.close IS NOT NULL
              {{ohl_est_filter}}
            ORDER BY b.date ASC
        ) sub
        ORDER BY sub.code, sub.date ASC
