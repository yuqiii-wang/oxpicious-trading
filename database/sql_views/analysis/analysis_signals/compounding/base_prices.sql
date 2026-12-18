-- The COMPOUNDING pass's BASE PRICE frame (2026-12-15): one row per
-- (code, date) of the sec_type's base OHLCV table with close — the SAME
-- price expression as the family fetches (PRICE_SOURCE[sec_type]) and
-- the OHLC-estimated flag beside it, so the pass derives TWO grids the
-- engines measure on: the CLEAN grid (the flag excluded — mov_rsi /
-- bollinger / momentum / rebound / macd / crowdedness / volatility /
-- seesaw) and EVERY close row (no exclusion — the money-flow families
-- vwap / mfi / cmf / ad, fetch/inputs/_money_flow/money_flow_inputs.sql).
-- On each the pass's forward blend (the engines' _attach_forward_for
-- arithmetic: 0/3/5/10/20d, weights .10/.15/.50/.15/.10) and its
-- attach_trend classification reproduce the family frames' measurement
-- axes. PER-CODE LATERAL shape (the rf_break precedent,
-- fetch/inputs/_rf_break/rf_inputs.sql).
-- Serves analysis/analysis_signals/compounding/fetch.py
-- (CompoundingFetch.base_prices, in _FETCH_CODE_CHUNK chunks).
-- args:
--   codes: value text[] — the chunk's sorted codes ($1)
--   price_expr: fragment — the mov_ave_spread price expression
--   base_table: fragment — the sec_type's base OHLCV source
        WITH req(code) AS (
            SELECT unnest({{codes}}::text[])
        )
        SELECT sub.*
        FROM req
        CROSS JOIN LATERAL (
            SELECT b.code,
                   extract(epoch from b.date)::float8 AS date,
                   {{price_expr}}::float8 AS price,
                   COALESCE(b.is_ohl_estimated, FALSE) AS ohl_est
            FROM {{base_table}}
            WHERE b.code = req.code
              AND b.close IS NOT NULL
            ORDER BY b.date ASC
        ) sub
        ORDER BY sub.code, sub.date ASC
