-- The sec_type's FULL code universe — the DEFAULT run scope of every
-- security pipeline (_common.code_scope.CodeScope.resolve, --codes 'all'
-- or no --codes at all): distinct codes with at least one close row in
-- the sec_type's base OHLCV table. Resolved at RUN TIME, never a stored
-- list — the scope is a passed argument, not a constant in a pipeline,
-- a view or the UI (the 10 study indices are the 'test' scope only).
-- Executed by _common/code_scope.py (CodeScope.resolve).
-- args:
--   base_table: fragment — SEC_TYPE_BASE_STATS_TABLE[sec_type]
    SELECT DISTINCT ibs.code
    FROM {{base_table}} ibs
    WHERE ibs.close IS NOT NULL
    ORDER BY ibs.code
