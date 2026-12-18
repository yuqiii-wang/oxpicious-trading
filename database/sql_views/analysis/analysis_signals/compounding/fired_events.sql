-- The COMPOUNDING pass's FIRED day-side frame (2026-12-15): every
-- POSITIVE standalone-tier event of the scope's codes — the families'
-- history_signals rows (confidence >= 0, buy / sell) UNION ALL the custom
-- tier's positive fires (analysis_signals.custom_signals — a PARTNER
-- family, never a twin bearer: the custom tier keeps its own rule
-- tables) UNION ALL the options families' OBSERVATIONAL events (the
-- options co-fire window, widened 2026-12-16 by the euphoria-peak flag:
-- the wall breaches + ovix_euphoria_peak — their rows are wait rows
-- (action wait) so they carry no side here; the fetch maps each to its
-- side in Python off the sub type, compounding.config OBSERVATION_SIDE;
-- a PARTNER of the options window only, never a twin bearer and never a
-- same-day co-fire family). The no-action marks and
-- the REJECT rows carry NEGATIVE confidence and are no fire; the
-- portfolio source layer's rows (is_in_portfolio TRUE) mirror standalone
-- triggers and are no second family. One row per event — a family's
-- several sub types firing one day are several rows (the pass counts
-- DISTINCT families per (code, date, action)). PER-CODE LATERAL shape
-- (the rf_break precedent).
-- Serves analysis/analysis_signals/compounding/fetch.py
-- (CompoundingFetch.fired_events, in _FETCH_CODE_CHUNK chunks).
-- args:
--   codes: value text[] — the chunk's sorted codes ($1)
--   sec_type: value smallint — the scope's sec_type code ($2)
--   obs_types: value smallint[] — the OBSERVATIONAL partner families'
--              signal_type codes (options_wall + options_vix — the
--              euphoria-peak flag is the vix family's only
--              wait-emitting sub; static.label_dim, bound by the fetch)
        WITH req(code) AS (
            SELECT unnest({{codes}}::text[])
        )
        SELECT sub.*
        FROM req
        CROSS JOIN LATERAL (
            SELECT h.code,
                   extract(epoch from h.date)::float8 AS date,
                   h.signal_type::int AS signal_type,
                   h.signal_sub_type::int AS signal_sub_type,
                   h.action::int AS action,
                   h.regime_state::int AS regime_state,
                   FALSE AS is_custom,
                   FALSE AS is_obs
            FROM analysis_signals.history_signals h
            WHERE h.sec_type = {{sec_type}}
              AND h.code = req.code
              AND NOT h.is_in_portfolio
              AND h.confidence >= 0
              AND h.action IN (0, 1)
            UNION ALL
            SELECT c.code,
                   extract(epoch from c.date)::float8 AS date,
                   c.signal_type::int AS signal_type,
                   c.signal_sub_type::int AS signal_sub_type,
                   c.action::int AS action,
                   NULL::int AS regime_state,
                   TRUE AS is_custom,
                   FALSE AS is_obs
            FROM analysis_signals.custom_signals c
            WHERE c.sec_type = {{sec_type}}
              AND c.code = req.code
              AND c.confidence >= 0
              AND c.action IN (0, 1)
            UNION ALL
            SELECT w.code,
                   extract(epoch from w.date)::float8 AS date,
                   w.signal_type::int AS signal_type,
                   w.signal_sub_type::int AS signal_sub_type,
                   NULL::int AS action,
                   NULL::int AS regime_state,
                   FALSE AS is_custom,
                   TRUE AS is_obs
            FROM analysis_signals.history_signals w
            WHERE w.sec_type = {{sec_type}}
              AND w.code = req.code
              AND NOT w.is_in_portfolio
              AND w.signal_type = ANY({{obs_types}}::smallint[])
              AND w.action = 2
              AND w.confidence >= 0
        ) sub
        ORDER BY sub.code, sub.date
