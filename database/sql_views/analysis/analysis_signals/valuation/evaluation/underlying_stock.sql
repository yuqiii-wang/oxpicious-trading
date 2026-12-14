-- Valuation EVALUATION frame — the STOCK scope's UNDERLYING movement
-- curve (the performance evaluation's target 1 'underlying', added
-- 2026-12-07, user-directed "add another dim for underlying curve not
-- pe no benchmark the curve 1,2,3,5 year highs and lows"): the chain of
-- the SOURCE-PUBLISHED daily changes — stats.stock_basic_stats.
-- pct_change (涨跌幅, the exchange's own % change, computed against the
-- adjusted reference on ex-dividend / split days). A raw stock close
-- jumps at every split / dividend; the published change chain is the
-- holder's movement and is measured as a % change vs the entry — so
-- the chain's base level (1.0 at each code's first row, compounded in
-- the fetch layer) is arbitrary and never stored.
--
-- Serves analysis.valuation (ValuationEvaluation — the underlying
-- target of the pe rule; the fetch layer compounds the chain).
-- args:
--   codes:            value text[] — the run's PASSED scope, the stored
--                      code forms (stock codes keep their exchange
--                      suffix); an EMPTY array = every stock with rows
    SELECT b.code,
           extract(epoch FROM b.date)::float8 AS date_epoch,
           b.pct_change::float8 AS pct
    FROM stats.stock_basic_stats b
    WHERE b.close IS NOT NULL
      AND (cardinality({{codes}}::text[]) = 0 OR b.code = ANY({{codes}}::text[]))
