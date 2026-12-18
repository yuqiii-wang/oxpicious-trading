-- The forecast's --archive compare — the SOURCE side: per code, the
-- newest (date) of the signal events the strategy frame reads, with the
-- collector's event-leg predicates (is_in_portfolio = FALSE, the
-- buy/sell actions, confidence >= 0) over the run's families. Keys
-- only, frontier grain — the forecast register legitimately holds no
-- row per event day (it registers the CURRENT anchor per pass), so the
-- plan is the code set whose newest source event sits PAST its newest
-- registered anchor (a decision never registered for the events the
-- tier has since recorded), not a per-day key compare.
-- Serves strategy/forecast_next_day/archive.py (ForecastArchivePlan).
-- args:
--   sec_type: value smallint — the sec_type's SEC_TYPE_CODE
--   signal_types: value smallint[] — the gate families' signal_type codes
--   codes: value text[] — the run's resolved scope
    SELECT h.code, MAX(h.date) AS last_event_date
      FROM analysis_signals.history_signals h
     WHERE h.sec_type = {{sec_type}}::smallint
       AND h.signal_type = ANY({{signal_types}}::smallint[])
       AND h.is_in_portfolio = FALSE
       AND h.action = ANY({{actions}}::smallint[])
       AND h.confidence >= 0
       AND h.code = ANY({{codes}}::text[])
     GROUP BY h.code
