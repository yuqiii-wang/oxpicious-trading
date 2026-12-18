-- Valuation EVALUATION frame — the INDUSTRY scope's UNDERLYING movement
-- curve (the performance evaluation's target 1 'underlying', added
-- 2026-12-07, user-directed "add another dim for underlying curve not
-- pe no benchmark the curve 1,2,3,5 year highs and lows"): the
-- industry's own composite level — stats.industry_basic_stats.
-- mean_close, the cross-sectional mean of the member indices' closes
-- rebased to 100 on each member's first date (the same composite basis
-- the industry's mean_pe prices). A composite LEVEL, no split concept;
-- the % change vs an entry is level-division (member composition
-- changes ride the composite like they ride the PE).
--
-- Serves analysis.valuation (ValuationEvaluation — the underlying
-- target of the pe rule).
-- args:
--   codes:            value text[] — the run's PASSED scope (industry
--                      ids); an EMPTY array = every industry with rows
    SELECT b.industry_id AS code,
           extract(epoch FROM b.date)::float8 AS date_epoch,
           b.mean_close::float8 AS level
    FROM stats.industry_basic_stats b
    WHERE b.mean_close IS NOT NULL
      -- ONE row per (industry_id, date, pool_size, aggregation_src) —
      -- pool_size 3 ('all', the static.label_dim 'pool_size' code) +
      -- aggregation_src 3 (the 'aggregation_src' code, the composite row
      -- the industry PE prices; pe.sql: pool 'all'); the other pools /
      -- the per-source margin rows (NULL mean_close) would fan the curve
      -- grid out under the join
      AND b.pool_size = 3
      AND b.aggregation_src = 3
      AND (cardinality({{codes}}::text[]) = 0 OR b.industry_id = ANY({{codes}}::text[]))
