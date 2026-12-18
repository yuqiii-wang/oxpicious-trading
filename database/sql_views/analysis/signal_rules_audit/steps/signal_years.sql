-- Calendar years that carry standalone trading signal events at the
-- scope — history_signals' standalone trading tier UNION the custom
-- tier's positive fires (signal_type 20; the 2026-12-16 audit widening).
-- Years absent here never materialize audit rows (a groupby emits
-- nothing for them), so incremental targeting must treat them as
-- covered — otherwise every run re-targets event-free years forever.
-- args:
--   sec_type: value smallint — the audit's security scope (0=etf 1=index 2=stock)
SELECT EXTRACT(YEAR FROM h.date)::int4 AS year
FROM analysis_signals.history_signals h
WHERE h.sec_type = {{sec_type}}::smallint
  AND h.is_in_portfolio = FALSE
  AND h.confidence >= 0
  AND h.action IN (0, 1)
UNION
SELECT EXTRACT(YEAR FROM c.date)::int4 AS year
FROM analysis_signals.custom_signals c
WHERE c.sec_type = {{sec_type}}::smallint
  AND c.confidence >= 0
  AND c.action IN (0, 1)
