-- Valuation EVALUATION frame — an equity scope's UNDERLYING movement
-- curve (the performance evaluation's target 1 'underlying', added
-- 2026-12-07, user-directed "add another dim for underlying curve not
-- pe no benchmark the curve 1,2,3,5 year highs and lows"): for an INDEX
-- the underlying is the index itself — stats.index_basic_stats.close,
-- the raw level (an index never splits; the % change vs an entry is
-- level-division).
--
-- One row per published close (the valuation curve's own calendar: the
-- index PE rides index_valuation, so the evaluation aligns this frame
-- onto the curve's row grid by date — a curve date without a close row
-- leaves the underlying null there and any horizon window over it
-- never matures).
--
-- Serves analysis.valuation (ValuationEvaluation — the underlying
-- target of the pe rule).
-- args:
--   codes:            value text[] — the run's PASSED scope, the stored
--                      code forms (index codes are bare); an EMPTY
--                      array = every code with a close
    SELECT b.code,
           extract(epoch FROM b.date)::float8 AS date_epoch,
           b.close::float8 AS level
    FROM stats.index_basic_stats b
    WHERE b.close IS NOT NULL
      AND (cardinality({{codes}}::text[]) = 0 OR b.code = ANY({{codes}}::text[]))
