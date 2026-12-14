-- Valuation EVALUATION frame — the ETF scope's UNDERLYING movement
-- curve (the performance evaluation's target 1 'underlying', added
-- 2026-12-07, user-directed "add another dim for underlying curve not
-- pe no benchmark the curve 1,2,3,5 year highs and lows"): the chain of
-- the SOURCE-PUBLISHED daily changes — stats.etf_basic_stats.pct_change
-- (涨跌幅, the exchange's own % change, computed against the adjusted
-- reference on ex-dividend / split days). Raw ETF closes jump at
-- corporate actions; the published change chain is the holder's
-- movement and is measured as a % change vs the entry — so the chain's
-- base level (1.0 at each code's first row, compounded in the fetch
-- layer) is arbitrary and never stored.
--
-- Serves analysis.valuation (ValuationEvaluation — the underlying
-- target of the pe rule; the fetch layer compounds the chain).
-- args:
--   codes:            value text[] — the run's PASSED scope (etf codes
--                      are bare); an EMPTY array = every ETF with rows
    SELECT b.code,
           extract(epoch FROM b.date)::float8 AS date_epoch,
           b.pct_change::float8 AS pct
    FROM stats.etf_basic_stats b
    WHERE b.close IS NOT NULL
      AND (cardinality({{codes}}::text[]) = 0 OR b.code = ANY({{codes}}::text[]))
