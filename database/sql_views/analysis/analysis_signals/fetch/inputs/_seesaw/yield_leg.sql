-- The seesaw family's YIELD LEG (the see-saw gauge's debt side): the
-- headline ChinaBond treasury tenor series (config SS_YIELD_LEG —
-- cb_10y), one row per published date. The gauge's market-level
-- trigger series — merged by date onto the family's per-code frame
-- (rows before its first publication carry NULL, and no candidate can
-- fire there).
-- args:
--   treasury_table: fragment — stats.debt_treasury
--   yield_col:      fragment — the yield column name (cb_10y)
    SELECT EXTRACT(EPOCH FROM date)::float8 AS date,
           {{yield_col}}::float8 AS yld
    FROM {{treasury_table}}
    WHERE {{yield_col}} IS NOT NULL
    ORDER BY date ASC
