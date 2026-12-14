-- Market-beta index series — the light close + trading_amount daily series
-- for the given index codes (stats.index_basic_stats). The shared read for
-- panels that plot only close / turnover (the market-trend overview, the
-- benchmark overlay series) — the full OHLC+MA baseline bundles are overkill
-- there (4 full-history bundles per market-trend render before this endpoint).
-- args:
--   codes: value text[] — the index codes to fetch
SELECT code, date, close, trading_amount
FROM stats.index_basic_stats
WHERE code = ANY({{codes}}::text[])
ORDER BY code, date ASC
