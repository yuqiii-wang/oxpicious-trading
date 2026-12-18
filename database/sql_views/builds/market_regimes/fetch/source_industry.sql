-- Market regimes — per-(industry_id, date) price + trading_amount SOURCE
-- for the industry sec_type: the composite industry series
-- (stats.industry_basic_stats, pool_size = 3 'all' + aggregation_src = 3
-- 'all' slice — the SAME series the Margin Trends page plots; the src pin
-- skips the per-source margin rows, NULL mean_close). price = mean_close
-- (the equal-weighted member-mean composite; a membership change can bump
-- the vol leg for a few days — accepted, it is the only industry price
-- series and the regime is a coarse 4-state label).
-- args:
--   codes: value text[] — the industry_ids to load
--   lo: value date — lower date bound of the load (0001-01-01 = full
--                    per-industry history; the incremental build passes the
--                    warm-start window's floor)
    SELECT
        b.industry_id AS code,
        extract(epoch from b.date)::float8 AS date,
        b.mean_close::float8 AS price,
        b.total_trading_amount::float8 AS trading_amount
    FROM stats.industry_basic_stats b
    WHERE b.industry_id = ANY({{codes}}::text[])
      AND b.date >= {{lo}}::date
      AND b.pool_size = 3
      AND b.aggregation_src = 3
      AND b.mean_close IS NOT NULL AND b.mean_close > 0
      AND b.total_trading_amount IS NOT NULL AND b.total_trading_amount > 0
    ORDER BY b.industry_id, b.date ASC
