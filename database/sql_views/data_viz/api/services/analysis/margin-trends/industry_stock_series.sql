-- Margin Trends 'industry' attribution, STOCK category — the industry's
-- composition-union stock margin curve from
-- analysis.margin_industry_stock_composition (the
-- stats.industry_basic_stats membership pattern: the DISTINCT
-- (industry_id, stock_code) union of member indices' composition
-- snapshots — NOT the per-stock primary-industry stock side of
-- margin_industry_stats). ONE series per industry (code = industry_id,
-- the sec_type=3 label contract). DIRECT RETRIEVAL ONLY — the stored
-- columns come out as-is and every derived value is computed
-- consumer-side in margin-trends.ts from these raw columns:
--   margin_balance / margin_buy — the stored SUM (raw) or the *_norm
--     member AVERAGE (normalize=true; AVG over members with a NON-NULL
--     NON-ZERO rz_* on the date); already NULL on a no-contribution day
--     (the line BREAKS instead of dipping to 0);
--   n_members — members behind that date's average (sum/avg per side,
--     consumer-side, the same derivation the combined curve uses).
-- close/trading_amount come from stats.industry_basic_stats' STOCK
-- aggregation-source row (pool_size = 3 'all' + aggregation_src = 2
-- 'stock' — since 2026-12-18 the stock category's turnover context is
-- its OWN member-stock turnover instead of the blended composite row's
-- stock+ETF sum); regime joins stats.market_regimes sec_type=3 (the
-- composite's own regime labels).
-- Serves GET /api/analysis/margin-trends/industry-series
-- (?attribution=industry&category=stock, ?normalize=1|true)
-- args:
--   industry_id: value text — the industry whose composition-stock curve
--     to fetch
--   regime_decode: fragment — labelDecodeSql("regime", "r.regime")
  SELECT mi.industry_id, mi.date,
         mi.stock_margin_balance, mi.stock_margin_buy,
         mi.stock_margin_balance_norm, mi.stock_margin_buy_norm,
         ib.mean_close AS close, ib.total_trading_amount AS trading_amount,
         mr.regime
  FROM analysis.margin_industry_stock_composition mi
  LEFT JOIN LATERAL (
    SELECT mean_close, total_trading_amount
    FROM stats.industry_basic_stats b
    -- pool_size = 3 is the 'all' slice (static.label_dim 'pool_size');
    -- aggregation_src = 2 the member-stock turnover row ('stock'
    -- category's own source universe)
    WHERE b.industry_id = mi.industry_id AND b.date = mi.date
      AND b.pool_size = 3
      AND b.aggregation_src = 2
    LIMIT 1
  ) ib ON TRUE
  LEFT JOIN LATERAL (
    SELECT {{regime_decode}} AS regime
    FROM stats.market_regimes r
    -- sec_type stores its static.label_dim SMALLINT code (3 = industry)
    WHERE r.code = mi.industry_id AND r.date = mi.date AND r.sec_type = 3
    LIMIT 1
  ) mr ON TRUE
  WHERE mi.industry_id = {{industry_id}}::text
  ORDER BY mi.industry_id, mi.date
