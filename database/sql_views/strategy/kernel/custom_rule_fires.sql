-- The custom rules tier's POSITIVE fires, ONE ROW PER (code, date, rule,
-- side) — the GATE KERNEL's individual custom rule dims
-- (strategy/factors_and_algos/_custom/algo.py: the rules are the gate's
-- "custom:<sub_type>" dims beside the netted "custom" family dim). The
-- primary key (code, sec_type, signal_type, signal_sub_type, date,
-- action) guarantees one row per rule, day and side, so no aggregate is
-- needed: the fetch nets the two sides per rule in Python (a rule that
-- fired both sides on a day nets to no signal — the family's tie rule).
-- The NO-ACTION rules (negative confidence — NO BUY / NO SELL) stay out
-- (the history_signals pickup convention, as the netted fires view).
-- args:
--   sec_type_code: value int — the scope's static.label_dim 'sec_type' code
--   codes: value text[] — the run's PASSED scope (_common.code_scope.CodeScope), never a stored list
SELECT c.code,
       c.date,
       c.signal_sub_type,
       c.action,
       c.confidence,
       c.signal,
       c.signal_reference
FROM analysis_signals.custom_signals c
WHERE c.sec_type = {{sec_type_code}}::smallint
  AND c.confidence >= 0
  AND c.code = ANY({{codes}}::text[])
