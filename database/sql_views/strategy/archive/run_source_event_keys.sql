-- The strategy singleton's --archive run-coverage compare — the SOURCE
-- side: the (date, code) keys of the signal events the run reads, with
-- EXACTLY the collector's event-leg predicates
-- (strategy/factors_and_algos/_algo/analysis_source.py _EVENT_LEGS /
-- fetch_signal_data: is_in_portfolio = FALSE, the buy/sell actions,
-- confidence >= 0 — the rows the backtest actually picks up). Keys only
-- (key-grain compare — the targets are derived decisions).
-- Serves strategy/_common/archive.py (RunSourceCoverageCompare).
-- args:
--   sec_type: value smallint — static.label_dim 'sec_type' code
--   signal_types: value smallint[] — the run's families' signal_type codes
--   codes: value text[] — the run's resolved scope
    SELECT h.date, h.code
      FROM analysis_signals.history_signals h
     WHERE h.sec_type = {{sec_type}}::smallint
       AND h.signal_type = ANY({{signal_types}}::smallint[])
       AND h.is_in_portfolio = FALSE
       AND h.action = ANY({{actions}}::smallint[])
       AND h.confidence >= 0
       AND h.code = ANY({{codes}}::text[])
