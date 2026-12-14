-- The money-flow families' universe (the crowdedness / volatility
-- data-driven precedent, INTERSECTED with the requested --codes scope so
-- --codes test still works): the requested codes with at least one
-- money-flow row that carries the FAMILY's inputs — turnover for vwap /
-- mfi, turnover + the published range for cmf / ad (a code without them
-- can never trigger; its pick-strip button is disabled on the UI).
-- Serves analysis/analysis_signals/fetch/inputs/_money_flow.py
-- resolve_money_flow_universe.
-- args:
--   sec_type_code: value smallint — the sec_type's label code
--   ready: fragment — the family's ready predicate over alias m
--          (config MONEY_FLOW_READY_SQL)
--   codes: value text[] — the requested codes
        SELECT DISTINCT m.code
        FROM analysis.mov_ave_money_flow m
        WHERE m.sec_type = {{sec_type_code}}
          AND m.code = ANY({{codes}})
          AND {{ready}}
        ORDER BY m.code ASC
