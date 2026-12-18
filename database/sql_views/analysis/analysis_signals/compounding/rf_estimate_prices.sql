-- The COMPOUNDING pass's RF-BREAK price frame (2026-12-15): the
-- rf_break family's own row grid — the roof/floor estimates table's
-- breakout-method rows (method IN the family's RF_BREAK_METHODS),
-- MAX-aggregated per (code, date), the price the estimates table's own
-- today_close (the closes its levels were computed on) — exactly the
-- population fetch/inputs/_rf_break/rf_inputs.sql admits. The family's
-- cells measure their forward blend and attach_trend classification on
-- THIS grid, so its co-fire twins must too. PER-CODE LATERAL shape
-- (the rf_break precedent — one runtime-pruned index range per code on
-- the partitioned estimates table).
-- Serves analysis/analysis_signals/compounding/fetch.py
-- (CompoundingFetch.rf_estimate_prices, in _FETCH_CODE_CHUNK chunks).
-- args:
--   codes: value text[] — the chunk's sorted codes ($1)
--   rf_estimate_table: fragment — analysis.mov_ave_spreads_roof_floor_estimates
--   sec_type: value smallint — the scope's sec_type code ($2)
--   method_codes: fragment — the family's method codes ("1,5")
        WITH req(code) AS (
            SELECT unnest({{codes}}::text[])
        )
        SELECT sub.*
        FROM req
        CROSS JOIN LATERAL (
            SELECT e.code,
                   extract(epoch from e.date)::float8 AS date,
                   max(e.today_close)::float8 AS price
            FROM {{rf_estimate_table}} e
            WHERE e.sec_type = {{sec_type}}
              AND e.code = req.code
              AND e.method IN ({{method_codes}})
            GROUP BY e.code, e.date
            ORDER BY e.date ASC
        ) sub
        ORDER BY sub.code, sub.date ASC
