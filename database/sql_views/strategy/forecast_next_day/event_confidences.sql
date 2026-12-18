-- The SIGNAL NORMALIZATION's rank pools (the kernel comb's input stage,
-- strategy/factors_and_algos/_kernel/normalize.py): per (code, family,
-- side) the ASCENDING confidences of the events the strategy's fetch
-- picks up — the SAME population the collector's event legs read
-- (analysis_signals.history_signals, the STANDALONE tier, buy / sell,
-- confidence >= 0, DISTINCT ON (code, date) with the lowest sub_type
-- winning). A synthetic-day event's size is its projected confidence's
-- weak-precedence percentile rank inside its own pool — (1 + #pool
-- values <= it) / (1 + #pool) — mapped onto the engine band; the ranker
-- bounds each pool to the 5y lookback cap of the anchor
-- (evaluation.OwnHistoryRanker), so the event DATES ride along aligned
-- with the confidence order. Reads seek the PK prefix (code, sec_type,
-- signal_type) per code.
-- args:
--   events_table: fragment — analysis_signals.history_signals
--   sec_type: value smallint — the sec_type's SEC_TYPE_CODE
--   codes: value text[] — the run's codes
--   signal_type_codes: value smallint[] — the scenario-evaluable families
--   actions: value smallint[] — the pickup actions (buy, sell)
SELECT e.code, e.signal_type, e.action,
       array_agg(e.confidence ORDER BY e.confidence) AS confidences,
       array_agg(e.date ORDER BY e.confidence) AS dates
FROM (
    SELECT DISTINCT ON (code, date)
        code, date, signal_type, action, confidence
    FROM {{events_table}}
    WHERE sec_type = {{sec_type}}
      AND signal_type = ANY({{signal_type_codes}})
      AND is_in_portfolio = FALSE
      AND action = ANY({{actions}})
      AND confidence >= 0
      AND code = ANY({{codes}})
    ORDER BY code, date, signal_sub_type
) e
GROUP BY e.code, e.signal_type, e.action
