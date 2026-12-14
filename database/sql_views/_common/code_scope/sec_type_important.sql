-- The sec_type's IMPORTANT code scope (_common.code_scope.CodeScope.resolve,
-- --codes 'important'): distinct codes with importance_rank <= max_rank in
-- stats.sec_importance_ranks AND at least one close row in the sec_type's
-- base OHLCV table. Resolved at RUN TIME, never a stored list.
-- Executed by _common/code_scope.py (CodeScope.resolve).
-- args:
--   base_table: fragment — SEC_TYPE_BASE_STATS_TABLE[sec_type]
--   sec_type_code: value smallint — SEC_TYPE_CODE[sec_type]
--   max_rank: value smallint — maximum importance_rank inclusive (1 = curated ranks 0-1)
    SELECT DISTINCT ibs.code
    FROM {{base_table}} ibs
    JOIN stats.sec_importance_ranks r
      ON r.code = ibs.code
     AND r.sec_type = {{sec_type_code}}::smallint
     AND r.importance_rank <= {{max_rank}}::smallint
    WHERE ibs.close IS NOT NULL
    ORDER BY ibs.code
