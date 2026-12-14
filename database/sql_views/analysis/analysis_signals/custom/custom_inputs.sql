-- The CUSTOM rules tier's input frame — the base OHLCV frame's open +
-- close per (code, date) + the PRECOMPUTED EMA6 (the two ema6_* rules'
-- slope MA — 2026-12-12, user-directed "update to EMA6 ... there is
-- existing EMA6 in analysis so do not duplicate calculation"):
-- stats.{sec_type}_tech_stats.ema6 LEFT JOINed per (code, date) — the
-- macd family's value-source precedent (ONE EMA construction in the
-- repo, read never recomputed; NULL where the tech_stats build has no
-- row yet — a base row newer than the last build — and a NULL slope
-- breaks every run, so no trigger invents there). ETF's tech_stats
-- EMAs are adjusted-close based — the same space the adjusted
-- open/close pair reads.
--
-- PER-CODE LATERAL shape (the family-fetch precedent — see
-- analysis/analysis_signals/fetch/inputs/_macd/macd_inputs.sql): per
-- requested code every scan is one runtime-pruned index range on one
-- hash partition; chunks ride _shared.fetch_lateral_input_rows.
-- ETF reads the ADJUSTED open/close pair (COALESCE onto the raw base
-- columns — one adjusted price space, the PRICE_SOURCE convention; a
-- raw open against an adjusted close would corrupt the gap on split
-- days). The OHLC-estimated exclusion drops the synthetic-OHLC rows
-- (is_ohl_estimated — an estimated open is not a real gap).
--
-- THE TRIGGER-DAY COLUMNS (2026-12-13, user-directed "study improvements
-- ... by adding more conditions"): the day's high / low (the close
-- position inside the day's range — ETF reads the ADJUSTED bounds, the
-- ma-spread source frame's convention, consistent with its adjusted
-- pair) and its trading_amount (the day's turnover vs its own recent
-- mean). The amount source is the house AMOUNT_SOURCE — the base stats
-- alias carries trading_amount for indices only; etf/stock amounts live
-- in the separate liquidity-margin stores, LEFT JOINed as m (NULL where
-- the store has no row — no reading, never a drop).
-- args:
--   codes: value text[] — the sorted requested codes ($1)
--   base_table: fragment — the sec_type's base OHLCV source (PRICE_SOURCE)
--   open_expr: fragment — the open expression (b.open / the etf COALESCE)
--   high_expr: fragment — the high expression (b.high / the etf COALESCE)
--   low_expr: fragment — the low expression (b.low / the etf COALESCE)
--   close_expr: fragment — the close expression (b.close / the etf COALESCE)
--   amount_expr: fragment — the trading_amount expression (b. / m.)
--   amount_join: fragment — the liquidity-margin LEFT JOIN (etf/stock;
--                            empty on index — the amount rides the base)
--   tech_stats_table: fragment — stats.{sec_type}_tech_stats
--   ohl_est_filter: fragment — the OHLC-estimated exclusion predicate
        WITH req(code) AS (
            SELECT unnest({{codes}}::text[])
        )
        SELECT sub.*
        FROM req
        CROSS JOIN LATERAL (
            SELECT b.code,
                   extract(epoch from b.date)::float8 AS date,
                   {{open_expr}}::float8 AS open,
                   {{high_expr}}::float8 AS high,
                   {{low_expr}}::float8 AS low,
                   {{close_expr}}::float8 AS close,
                   {{amount_expr}}::float8 AS trading_amount,
                   ts.ema6::float8
            FROM {{base_table}}
            LEFT JOIN {{tech_stats_table}} ts
                   ON ts.code = req.code AND ts.date = b.date
            {{amount_join}}
            WHERE b.code = req.code
              AND b.close IS NOT NULL
              AND {{open_expr}} IS NOT NULL
              {{ohl_est_filter}}
            ORDER BY b.date ASC
        ) sub
        ORDER BY sub.code, sub.date ASC
