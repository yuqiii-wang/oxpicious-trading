-- The COMPOUNDING pass's MA-CROSS price frame (2026-12-15): the
-- ma_cross family's own row grid — the mov_ave gap table's
-- (code, date) population LEFT JOINed to the base price (rows without
-- a base price are dropped, exactly as fetch/inputs/_ma_cross/
-- ma_inputs.sql admits them: KEYED ON THE DETAIL TABLE, NO OHLC-
-- estimated exclusion). The family's cells measure their forward blend
-- and attach_trend classification on THIS grid, so its co-fire twins
-- must too. PER-CODE LATERAL shape (the rf_break precedent).
-- Serves analysis/analysis_signals/compounding/fetch.py
-- (CompoundingFetch.ma_gap_prices, in _FETCH_CODE_CHUNK chunks).
-- args:
--   codes: value text[] — the chunk's sorted codes ($1)
--   price_expr: fragment — the mov_ave_spread price expression
--   ma_gap_table: fragment — analysis.mov_ave_spreads_detail
--   base_table: fragment — the sec_type's base OHLCV source
--   sec_type: value smallint — the scope's sec_type code ($2)
        WITH req(code) AS (
            SELECT unnest({{codes}}::text[])
        )
        SELECT sub.*
        FROM req
        CROSS JOIN LATERAL (
            SELECT d.code,
                   extract(epoch from d.date)::float8 AS date,
                   {{price_expr}}::float8 AS price
            FROM {{ma_gap_table}} d
            LEFT JOIN {{base_table}}
                   ON b.code = d.code AND b.date = d.date
            WHERE d.sec_type = {{sec_type}}
              AND d.code = req.code
              AND {{price_expr}} IS NOT NULL
            ORDER BY d.date ASC
        ) sub
        ORDER BY sub.code, sub.date ASC
