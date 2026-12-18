-- The run's codes' trailing money-flow rows (analysis.mov_ave_money_flow
-- — the ma-spread pipeline's money_flow step), oldest-first: the mfi
-- columns of the tail grid's windows (MFI_ENTRY_WINDOWS — the mfi tail
-- cells' ADAPTIVE bars' input, the rsi bars' construction over the
-- stored MFI series) and the vwap band's vwap_20_dev (the
-- vwap20_stretch cells' STORED value — what the episode K-absorb reads
-- on the recent REAL days; the synthetic day recomputes it). Thin
-- warmup rows carry NULLs. Every bar is AS OF a target day — the
-- quantile over the trailing window of values strictly before it
-- (the engine's shift-1: the synthetic day's bar INCLUDES the anchor
-- row, a real day's bar ends the row before it).
-- args:
--   mf_table: fragment — analysis.mov_ave_money_flow
--   sec_type: value smallint — the sec_type's SEC_TYPE_CODE
--   codes: value text[] — the run's codes
--   row_limit: value int — the per-code trailing row cap (bar window + 1)
--   mf_raw_cols: fragment — the mfi_{W} ::float8 select list
--   mf_cols: fragment — the outer plain mfi column names
SELECT code, date, {{mf_cols}}, vwap_20_dev FROM (
    SELECT m.code AS code, m.date AS date,{{mf_raw_cols}},
           m.vwap_20_dev::float8 AS vwap_20_dev,
           ROW_NUMBER() OVER (PARTITION BY m.code ORDER BY m.date DESC) AS rn
    FROM {{mf_table}} m
    WHERE m.sec_type = {{sec_type}} AND m.code = ANY({{codes}})
) ranked
WHERE rn <= {{row_limit}}
ORDER BY code, date
