-- Market regimes — per-(code, date) close + trading_amount SOURCE for the
-- stock sec_type (the regime legs' only inputs; close from
-- stats.stock_basic_stats, amount from stats.stock_liquidity_margin).
-- Close-less and zero-amount rows drop out here (a NULL close would zero
-- ret_1d and poison the vol leg).
-- args:
--   codes: value text[] — the stock codes to load
--   lo: value date — lower date bound of the load (0001-01-01 = full
--                    per-code history; the incremental build passes the
--                    warm-start window's floor). Repeated on the JOINED
--                    tables: the planner otherwise hash-joins the WHOLE
--                    basic_stats / liquidity tables on every read and the
--                    cost stops tracking the rows returned (a row dated
--                    before the floor can never match — the join key
--                    carries the date).
    SELECT
        i.code,
        extract(epoch from i.date)::float8 AS date,
        b.close::float8 AS price,
        m.trading_amount::float8
    FROM stats.stock_identity i
    JOIN stats.stock_basic_stats b ON b.date = i.date AND b.code = i.code
    JOIN stats.stock_liquidity_margin m ON m.date = i.date AND m.code = i.code
    WHERE i.code = ANY({{codes}}::text[])
      AND i.date >= {{lo}}::date
      AND b.date >= {{lo}}::date
      AND b.close IS NOT NULL
      AND m.date >= {{lo}}::date
      AND m.trading_amount IS NOT NULL AND m.trading_amount > 0
    ORDER BY i.code, i.date ASC
