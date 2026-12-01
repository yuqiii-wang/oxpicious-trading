-- Debt analytics pipeline (analysis.debt_analytics) — the indices'
-- daily close from stats.index_basic_stats: the equity leg of the
-- stock-bond see-saw (debt_stock_bond_seesaw — its return is the
-- close-to-close change over the index's consecutive rows).
-- args:
--   codes: value text[] — the run's code scope, the PASSED --codes value
--          (every index code on the nightly run; the one code on an
--          on-demand --code run)
    SELECT b.code,
           extract(epoch from b.date)::float8 AS date_epoch,
           b.close::float8                    AS close
    FROM stats.index_basic_stats b
    WHERE b.code = ANY({{codes}}::text[])
      AND b.close IS NOT NULL
    ORDER BY b.code, b.date
