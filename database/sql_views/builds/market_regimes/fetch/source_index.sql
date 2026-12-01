-- Market regimes — per-(code, date) close + trading_amount SOURCE for the
-- index sec_type (the regime legs' only inputs; close from
-- stats.index_basic_stats). Close-less and zero-amount rows drop out here
-- (a NULL close would zero ret_1d and poison the vol leg).
-- args:
--   codes: value text[] — the index codes to load
--   lo: value date — lower date bound of the load (0001-01-01 = full
--                    per-code history; the incremental build passes the
--                    warm-start window's floor)
    SELECT
        i.code,
        extract(epoch from i.date)::float8 AS date,
        b.close::float8 AS price,
        b.trading_amount::float8
    FROM stats.index_identity i
    JOIN stats.index_basic_stats b ON b.date = i.date AND b.code = i.code
    WHERE i.code = ANY({{codes}}::text[])
      AND i.date >= {{lo}}::date
      AND b.date >= {{lo}}::date
      AND b.close IS NOT NULL
      AND b.trading_amount IS NOT NULL AND b.trading_amount > 0
    ORDER BY i.code, i.date ASC
