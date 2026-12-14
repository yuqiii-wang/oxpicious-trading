-- The run's codes' trailing money-flow MFI rows (analysis.mov_ave_money_flow
-- — the ma-spread pipeline's money_flow step), oldest-first — the
-- forecast's MFI BAR input: the per-code adaptive trailing-window
-- quantile tails computed over the REAL history (the engine's bars are
-- SHIFTED one row, so the synthetic day never enters its own bar — the
-- live tier's fetch_rsi_tail_bars convention, widened to the run's
-- codes at once). The mfi columns are the tail grid's windows
-- (MFI_ENTRY_WINDOWS); thin warmup rows carry NULL mfi.
-- args:
--   mfi_table: fragment — analysis.mov_ave_money_flow
--   sec_type: value smallint — the sec_type's SEC_TYPE_CODE
--   codes: value text[] — the run's codes
--   row_limit: value int — the per-code trailing row cap (bar window + 1)
--   mfi_raw_cols: fragment — the mfi_{W} ::float8 select list
--   mfi_cols: fragment — the outer plain column names
SELECT code, date, {{mfi_cols}} FROM (
    SELECT m.code AS code, m.date AS date,{{mfi_raw_cols}},
           ROW_NUMBER() OVER (PARTITION BY m.code ORDER BY m.date DESC) AS rn
    FROM {{mfi_table}} m
    WHERE m.sec_type = {{sec_type}} AND m.code = ANY({{codes}})
) ranked
WHERE rn <= {{row_limit}}
ORDER BY code, date
