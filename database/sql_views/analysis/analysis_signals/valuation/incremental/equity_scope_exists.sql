-- Valuation pipeline (analysis/analysis_signals/valuation) — does the EQUITY target scope
-- hold ANY row yet? A first fill (no rows for the sec_type + valuation
-- type [+ the run's codes]) skips the missing-key read entirely: every
-- computed row is missing by definition, so materializing millions of
-- keys (the stock scope's ~7M) before the merge buys nothing. Once the
-- scope holds rows the exact per-key plan (equity_missing_keys.sql)
-- takes over.
-- Executed by analysis/analysis_signals/valuation/incremental.py.
-- args:
--   sec_type:       value smallint
--   valuation_type: value smallint
--   codes:          value text[] — the run's PASSED code scope
    SELECT EXISTS (
        SELECT 1 FROM analysis_signals.valuation v
        WHERE v.sec_type = {{sec_type}}
          AND v.valuation_type = {{valuation_type}}
          AND v.code = ANY({{codes}}::text[])
    ) AS has_rows
