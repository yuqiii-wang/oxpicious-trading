-- Risks pipeline (analysis/analysis_signals/risks) — the TREND risk
-- type's (risk_type 2, 2026-12-16) SOURCE frame: the security's
-- per-date close JOINED to its analysis.trend_days classification.
-- Full history per code: the leg runs and the trailing rank kernel
-- each need the code's whole trailing context. The close table is the
-- sec_type's own base-stats table (a {{close_table}} FRAGMENT — the
-- per-scope table the caller names, never a parameter value). Rows
-- exist where trend_days has a row (the signals tier's classified
-- days — close-backed by construction; a missing close still joins —
-- the STEP drops the row, and the missing-keys probe mirrors that
-- admission).
-- Serves analysis.analysis_signals.risks (RiskSources.fetch_trend_monotone).
-- args:
--   sec_type:     value smallint — 0 etf / 1 index / 2 stock (the
--                 scopes analysis.trend_days classifies)
--   codes:        value text[] — the run's PASSED code scope
--   close_table:  fragment — the sec_type's base-stats table
    SELECT t.code,
           extract(epoch FROM t.date)::float8 AS date_epoch,
           b.close::float8 AS close,
           t.trend::smallint AS trend
    FROM analysis.trend_days t
    LEFT JOIN {{close_table}} b
           ON b.code = t.code AND b.date = t.date
    WHERE t.sec_type = {{sec_type}}::smallint
      AND t.code = ANY({{codes}}::text[])
    ORDER BY t.code, t.date
