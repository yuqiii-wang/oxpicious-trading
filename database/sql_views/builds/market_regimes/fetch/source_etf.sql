-- Market regimes — per-(code, date) price + trading_amount SOURCE for the
-- ETF sec_type (the regime legs' only inputs; same price semantics as the
-- forecast engines' fetch_analysis_inputs: the adjustment-adjusted close,
-- falling back to the raw close when no adjustment row exists). Close-less
-- and zero-amount rows drop out here (a NULL close would zero ret_1d and
-- poison the vol leg).
-- args:
--   codes: value text[] — the ETF codes to load
--   lo: value date — lower date bound of the load (0001-01-01 = full
--                    per-code history; the incremental build passes the
--                    warm-start window's floor)
    SELECT
        i.code,
        extract(epoch from i.date)::float8 AS date,
        COALESCE(a.adj_close, b.close)::float8 AS price,
        m.trading_amount::float8
    FROM stats.etf_identity i
    JOIN stats.etf_basic_stats b ON b.date = i.date AND b.code = i.code
    LEFT JOIN stats.etf_adjustment a ON a.date = i.date AND a.code = i.code
    JOIN stats.etf_liquidity_margin m ON m.date = i.date AND m.code = i.code
    WHERE i.code = ANY({{codes}}::text[])
      AND i.date >= {{lo}}::date
      AND b.date >= {{lo}}::date
      AND b.close IS NOT NULL
      AND m.date >= {{lo}}::date
      AND m.trading_amount IS NOT NULL AND m.trading_amount > 0
    ORDER BY i.code, i.date ASC
