-- The run's codes' trailing source rows for the money-flow families'
-- SYNTHETIC-DAY value recompute (the forecast's ScenarioValues): close,
-- high, low, trading_amount (成交额, yuan) and the OHLC-estimated flag
-- per day, oldest-first, over the PRICE_SOURCE base of the run's
-- sec_type. UNLIKE the closes ladder the OHLC-estimated rows STAY —
-- they are VALID money-flow rows (input_mode close_volume: TP = close,
-- turnover > 0); the TP / validity conventions live in values.py.
-- The AMOUNT rides the shared AMT_SOURCE (analysis/mov_ave_spread/
-- config/price_sources.py): index / industry carry it on the base
-- table, ETF / stock on their *_liquidity_margin LEFT JOIN (2026-12-13
-- fix — the bare-base b.trading_amount broke the first stock forecast
-- after the liquidity-margin move: UndefinedColumnError, strategy_daily
-- step 5 exit 1); macro has none (NULL).
-- args:
--   price_base: fragment — the PRICE_SOURCE base table/alias per sec_type
--   amt_join: fragment — the AMT_SOURCE join clause ('' when the
--     amount lives on the base)
--   amt_expr: fragment — the AMT_SOURCE trading_amount expression
--   codes: value text[] — the run's codes
--   row_limit: value int — the per-code trailing row cap (calendar
--     rows; ≥ the largest window's valid-row need even with turnover
--     gaps)
SELECT code, date, close, high, low, trading_amount, is_ohl_estimated FROM (
    SELECT b.code AS code, b.date AS date,
           b.close::float8 AS close,
           b.high::float8 AS high,
           b.low::float8 AS low,
           ({{amt_expr}})::float8 AS trading_amount,
           b.is_ohl_estimated AS is_ohl_estimated,
           ROW_NUMBER() OVER (PARTITION BY b.code ORDER BY b.date DESC) AS rn
    FROM {{price_base}}
    {{amt_join}}
    WHERE b.code = ANY({{codes}})
      AND b.close IS NOT NULL
) ranked
WHERE rn <= {{row_limit}}
ORDER BY code, date
