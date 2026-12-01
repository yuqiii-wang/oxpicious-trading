-- Oracle pipeline (analysis.oracle_signals) — the data-driven run
-- universe: every code with close data in the sec_type's own
-- basic-stats table. Every sec_type resolves through this view since the
-- 2026-11-28 widening (the index run was a fixed 10-code study list
-- before — the study indices are the test scope only, never a stored
-- run scope); a narrowed run is the --code argument.
-- args: bars_table: fragment — SEC_TYPE_SOURCES[sec_type].bars_table
    SELECT DISTINCT ibs.code
    FROM {{bars_table}} ibs
    WHERE ibs.close IS NOT NULL
    ORDER BY ibs.code
