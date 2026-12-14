-- The money-flow families' VALUE SOURCE horizon — per-code max(date) in
-- analysis.mov_ave_money_flow over the rows that carry the family's
-- inputs (the incremental skip compares it against the family's latest
-- measured date; a sec_type-wide maximum would never let a scoped run
-- skip). Serves analysis/analysis_signals/run.py _source_horizon_sql
-- (the vwap / mfi / cmf / ad labels).
-- args:
--   sec_type_code: fragment — the sec_type smallint literal
--   ready: fragment — the family's ready predicate over alias m
--          (config MONEY_FLOW_READY_SQL)
--   codes: value text[] — the requested codes (the ONLY $ param; the
--          caller appends the code list to the leading params)
        SELECT m.code, max(m.date) AS latest
        FROM analysis.mov_ave_money_flow m
        WHERE m.sec_type = {{sec_type_code}}
          AND {{ready}}
          AND m.code = ANY({{codes}})
        GROUP BY m.code
