-- Volatility pipeline (analysis.volatility) — each scoped code's newest
-- bar date and bar count in the sec_type's own basic-stats table
-- (stats.{etf,index,stock}_basic_stats — passed as a fragment arg): the
-- SOURCE side of the per-code incremental plan. A code is behind when its
-- frontier runs past its newest analysis.volatility row, has no row at
-- all, or carries MORE bars than the panel holds rows (an interior hole —
-- a backdated bar that landed after newer dates were built); the run
-- then writes its rows past its built-through date, the hole case its
-- whole history.
-- Executed by analysis/volatility/incremental.py (IncrementalPlanner.plan).
-- args: bars_table: fragment — SEC_TYPE_SOURCES[sec_type].bars_table
--       codes: value text[] — the run's code scope
    SELECT ibs.code, MAX(ibs.date) AS last_date, COUNT(*) AS n_rows
    FROM {{bars_table}} ibs
    WHERE ibs.code = ANY({{codes}}::text[])
    GROUP BY ibs.code
    ORDER BY ibs.code
