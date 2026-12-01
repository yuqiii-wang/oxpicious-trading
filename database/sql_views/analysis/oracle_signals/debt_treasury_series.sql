-- Oracle pipeline (analysis.oracle_signals) — the DEBT run's TREASURY
-- yield series: the ChinaBond treasury curve (stats.debt_treasury) at
-- ONE standard tenor, one row per published session, the yield in %
-- (the LEVEL — the pipeline negates it into the engine so the v7
-- grammar's buy/sell land in bond terms). The credit curves read
-- debt_credit_series instead.
-- args:
--   tenor_col: fragment — the cb_<tenor> column (stats.debt_treasury)
        SELECT extract(epoch from date)::float8 AS date,
               {{tenor_col}}::float8 AS yld
        FROM stats.debt_treasury
        WHERE {{tenor_col}} IS NOT NULL
        ORDER BY date ASC
