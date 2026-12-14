-- Important codes for one sec_type (importance_rank <= max_rank in
-- stats.sec_importance_ranks), ordered by importance_rank then code.
-- Executed by _common/importance.py (fetch_important_codes_async).
-- args:
--   sec_type_code: value smallint — SEC_TYPE_CODE[sec_type]
--   max_rank: value smallint — maximum importance_rank inclusive (1 = curated ranks 0-1)
    SELECT code
    FROM stats.sec_importance_ranks
    WHERE sec_type = {{sec_type_code}}::smallint
      AND importance_rank <= {{max_rank}}::smallint
    ORDER BY importance_rank ASC, code ASC
