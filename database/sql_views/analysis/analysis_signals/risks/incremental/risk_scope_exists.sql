-- Risks pipeline (analysis/analysis_signals/risks) — does the target
-- scope hold ANY row yet? A first fill (no rows for the sec_type + the
-- rule's risk type + risk sub type [+ the run's codes]) skips the
-- missing-key read entirely: every computed row is missing by
-- definition. Once the scope holds rows the exact per-key plan
-- (risk_missing_keys.sql) takes over.
-- Executed by analysis/analysis_signals/risks/incremental.py.
-- args:
--   sec_type:      value smallint
--   risk_type:     value smallint
--   risk_sub_type: value smallint — the rule's sub type (the curve
--                  grain IS the rule grain, 2026-12-12)
--   codes:         value text[] — the run's PASSED code scope
    SELECT EXISTS (
        SELECT 1 FROM analysis_signals.risk r
        WHERE r.sec_type = {{sec_type}}
          AND r.risk_type = {{risk_type}}
          AND r.risk_sub_type = {{risk_sub_type}}
          AND r.code = ANY({{codes}}::text[])
    ) AS has_rows
