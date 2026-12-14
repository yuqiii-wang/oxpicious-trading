-- Valuation pipeline (analysis/analysis_signals/valuation) — the DEBT scope's stored
-- (code, date) target keys for one valuation type: the complement the
-- step diffs its computed frames against (the debt sources are small
-- full-history frames, so the missing set is an in-memory difference —
-- series codes live in the step's registry, not in a queryable source
-- column). Executed by analysis/analysis_signals/valuation/incremental.py.
-- args:
--   sec_type:       value smallint
--   valuation_type: value smallint
    SELECT v.code,
           extract(epoch from v.date)::float8 AS date_epoch
    FROM analysis_signals.valuation v
    WHERE v.sec_type = {{sec_type}}
      AND v.valuation_type = {{valuation_type}}
    ORDER BY v.code, v.date
