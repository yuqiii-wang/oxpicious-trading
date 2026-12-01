-- Volatility pipeline (analysis.volatility) — the data-driven universe
-- for a sec_type: every code with bars in the sec_type's own
-- basic-stats table (stats.{etf,index,stock}_basic_stats — passed as a
-- fragment arg). The DEFAULT run scope since 2026-11-29 for every
-- sec_type (the index run was a fixed 10-code study list before — the
-- study indices are the test scope only now, passed as --codes test);
-- resolved at run time, never a stored list.
-- args: bars_table: fragment — SEC_TYPE_SOURCES[sec_type].bars_table
    SELECT DISTINCT ibs.code
    FROM {{bars_table}} ibs
    ORDER BY ibs.code
