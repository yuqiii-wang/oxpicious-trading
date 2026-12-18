-- The CUSTOM rules tier's CONFLICT no-action rules' regular-fire read
-- (2026-12-16): the scope's REGULAR-family signal rows — one row per
-- (code, date, action) — from analysis_signals.history_signals, the
-- positive fires only (confidence >= 0; the wait rows excluded, the
-- negative-confidence REJECT rows excluded) and the requested codes
-- only (the conflict mark is a same-code same-day state: a custom rule's
-- fire whose day an OPPOSITE-side regular-family signal fired on the
-- SAME security). The custom tier's daily step runs AFTER
-- analysis.analysis_signals in the chain, so the fires are same-day
-- current; a narrowed run (--code / --codes) passes its own codes and
-- stays exact.
-- args:
--   sec_type_code: value int — the sec_type's label code
--   codes: value text[] — the sorted requested codes
        SELECT DISTINCT h.code,
               extract(epoch from h.date)::float8 AS date,
               h.action::int AS action
        FROM analysis_signals.history_signals h
        WHERE h.sec_type = {{sec_type_code}}::smallint
          AND h.confidence >= 0
          AND h.action IN (0, 1)
          AND h.code = ANY({{codes}}::text[])
        ORDER BY 1, 2 ASC
