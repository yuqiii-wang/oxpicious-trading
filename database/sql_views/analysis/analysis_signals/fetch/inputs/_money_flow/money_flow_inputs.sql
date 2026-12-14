-- The money-flow families' joined long-format input frame — the base
-- OHLCV frame with the money-flow value table
-- (analysis.mov_ave_money_flow — the ma-spread pipeline's money_flow
-- step: rolling / month-anchored VWAP + its sigma band, the Money Flow
-- Index, the Chaikin Money Flow, the A/D money flow volume + the Chaikin
-- oscillator, each row stamped with the OHLCV input mode its SOURCE
-- carried) LEFT JOINed per (sec_type, code, date) + the day-0
-- ohlcv-boost axis columns + the turnover-climax amt ratio. The
-- security ITSELF is traded (the indicator columns are the trigger,
-- the price the response axis — the crowdedness/volatility precedent).
--
-- NO OHLC-estimated exclusion here (unlike the OHLC-derived families):
-- a close + turnover source with synthesized bars rides the frame — its
-- VWAP / MFI are computable (the typical price is the close there) —
-- and input_mode says what each row carries; the rules that need the
-- published range (the vwap bounce / reject) filter on it.
--
-- PER-CODE LATERAL shape (2026-12-09, the rf_break precedent): the old
-- flat `b.code = ANY($1)` shape probed a 32-partition Append per outer
-- row per partner — plan cost 959k, ~13M index descents per stock-frame
-- call (monitor.sql_audit db4d8d9c, 83.5s avg); per requested code
-- every scan is one runtime-pruned index range on one hash partition
-- (row-identical md5 A/B, 2026-12-09; chunks ride
-- _shared.fetch_lateral_input_rows).
-- args:
--   codes: value text[] — the sorted requested codes ($1)
--   price_expr: fragment — the mov_ave_spread price expression
--   low_expr: fragment — the low expression (ETF: the adjusted bound)
--   high_expr: fragment — the high expression (ETF: the adjusted bound)
--   base_table: fragment — the sec_type's base OHLCV source
--   mf_table: fragment — analysis.mov_ave_money_flow
--   sec_type_code: fragment — the sec_type smallint literal (join keys)
--   pattern_table: fragment — the ohlc_gaps pattern axis store
--   px_vol_table: fragment — the (vol_state, px_speed) axis store
--   amt_select: fragment — the amt_ratio select expression
--   amt_joins: fragment — the amt_ratio join clauses
        WITH req(code) AS (
            SELECT unnest({{codes}}::text[])
        )
        SELECT sub.*
        FROM req
        CROSS JOIN LATERAL (
            SELECT b.code,
                   extract(epoch from b.date)::float8 AS date,
                   {{price_expr}}::float8 AS price,
                   {{low_expr}}::float8  AS low,
                   {{high_expr}}::float8 AS high,
                   m.vwap_20::float8, m.vwap_60::float8,
                   m.vwap_month::float8,
                   m.vwap_20_sd::float8, m.vwap_20_dev::float8,
                   m.mfi_6::float8, m.mfi_10::float8,
                   m.mfi_14::float8, m.mfi_20::float8,
                   m.ad_mfv::float8,
                   m.cmf_10::float8, m.cmf_20::float8, m.cmf_50::float8,
                   m.ad_osc::float8,
                   m.input_mode,
                   g.pattern,
                   p.vol_state::float8 AS vol_state,
                   p.px_speed::float8 AS px_speed,
                   {{amt_select}}
            FROM {{base_table}}
            LEFT JOIN {{mf_table}} m
                   ON m.sec_type = {{sec_type_code}}
                  AND m.code = req.code AND m.date = b.date
            LEFT JOIN {{pattern_table}} g
                   ON g.sec_type = {{sec_type_code}}
                  AND g.code = req.code AND g.date = b.date
            LEFT JOIN {{px_vol_table}} p
                   ON p.sec_type = {{sec_type_code}}
                  AND p.code = req.code AND p.date = b.date
            {{amt_joins}}
            WHERE b.code = req.code
              AND b.close IS NOT NULL
            ORDER BY b.date ASC
        ) sub
        ORDER BY sub.code, sub.date ASC
