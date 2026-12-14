-- The ma_cross family's joined long-format input frame, keyed on the
-- family's value source (analysis.mov_ave_spreads_detail — the table's
-- own price_vs_ma{20,60,120, 252} gaps + price_slope) with the price LEFT
-- JOINed from the base OHLCV table + the day-0 ohlcv-boost axis columns
-- + the turnover-climax amt ratio.
--
-- PER-CODE LATERAL shape (2026-12-09, the rf_break precedent): the old
-- flat `d.code = ANY($1)` shape seq-scanned ALL index_basic_stats
-- partitions for the b leg (its code filter rode d, so b got no index
-- path — monitor.sql_audit 9e2b3763, 32.6s avg) plus full-slice hash
-- joins per partner; per requested code every scan is one runtime-pruned
-- index range on one hash partition (row-identical md5 A/B, 2026-12-09;
-- chunks ride _shared.fetch_lateral_input_rows).
-- args:
--   codes: value text[] — the sorted requested codes ($1)
--   ma_gap_table: fragment — analysis.mov_ave_spreads_detail
--   price_expr: fragment — the mov_ave_spread price expression
--   gap_cols: fragment — the price_vs_ma{W}::float8 gap select list
--   base_table: fragment — the sec_type's base OHLCV source (alias b)
--   sec_type_code: fragment — the sec_type smallint literal (join + filter)
--   pattern_table: fragment — the ohlc_gaps pattern axis store
--   px_vol_table: fragment — the (vol_state, px_speed) axis store
--   amt_select: fragment — the amt_ratio select expression
--   amt_joins: fragment — the amt_ratio join clauses (the 252d turnover
--     MA rides the trading-amount table's own t join — the 2026-11-08
--     detail split moved the amt columns off the gap table)
        WITH req(code) AS (
            SELECT unnest({{codes}}::text[])
        )
        SELECT sub.*
        FROM req
        CROSS JOIN LATERAL (
            SELECT d.code,
                   extract(epoch from d.date)::float8 AS date,
                   {{price_expr}}::float8 AS price,
                   d.price_slope::float8 AS price_slope,
                   {{gap_cols}},
                   g.pattern,
                   p.vol_state::float8 AS vol_state,
                   p.px_speed::float8 AS px_speed,
                   {{amt_select}}
            FROM {{ma_gap_table}} d
            LEFT JOIN {{base_table}}
                   ON b.code = req.code AND b.date = d.date
            LEFT JOIN {{pattern_table}} g
                   ON g.sec_type = {{sec_type_code}}
                  AND g.code = req.code AND g.date = d.date
            LEFT JOIN {{px_vol_table}} p
                   ON p.sec_type = {{sec_type_code}}
                  AND p.code = req.code AND p.date = d.date
            {{amt_joins}}
            WHERE d.sec_type = {{sec_type_code}}
              AND d.code = req.code
              AND {{price_expr}} IS NOT NULL
            ORDER BY d.date ASC
        ) sub
        ORDER BY sub.code, sub.date ASC
