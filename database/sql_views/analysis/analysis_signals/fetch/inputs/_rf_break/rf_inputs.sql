-- The rf_break (roof/floor breakout) family's joined long-format input
-- frame: the DONCHIAN (method 1) and MEDIAN (method 5) estimate rows of
-- the roof/floor estimates table pivoted to one level column per
-- (method, window, side) + the estimates table's own today_close as the
-- price + the code's index PE + the day-0 ohlcv-boost axes.
--
-- PER-CODE LATERAL shape (2026-12-09 rewrite of the 2026-12-08 incident):
-- the old flat `e.code = ANY($1)` filter over the 67 GB / 333.8M-row
-- HASH(code)-partitioned estimates table misestimated every partition at
-- ~100% selectivity whenever the requested code list exceeded a
-- partition's n_distinct(code) ≈ 295 (the 355 important stocks; the 523
-- indices / 2,520 ETFs likewise) — the planner picked a parallel seq
-- scan of all 32 partitions plus full-table merge joins (cost 9.6e8),
-- the fetch held its AccessShareLocks for 6-7 minutes, and the REPLICA
-- cancelled it under max_standby_streaming_delay (SQLSTATE 40001
-- 'canceling statement due to conflict with recovery … holding a
-- relation lock for too long' — the 2026-12-08 19:52 / 20:25
-- signals_monthly stock-child failures). Driving the aggregation
-- PER REQUESTED CODE (CROSS JOIN LATERAL over a req(code) CTE) gives
-- every scan a runtime-pruned, parameterized `e.code = req.code` index
-- range: measured bit-identical output, 10 test codes 15.5s → 0.96s,
-- and the joined axes ride the same per-code constants (the joins key
-- on req.code / d.date inside the lateral).
-- args:
--   codes: value text[] — the sorted requested codes ($1)
--   rf_estimate_table: fragment — the roof/floor estimates table
--   sec_type_code: fragment — the sec_type smallint literal
--   method_codes: fragment — the family's method codes ("1,5")
--   level_cols: fragment — the FILTER-aggregated level select list
--   outer_level_cols: fragment — the "d."-prefixed level column list
--   pattern_table: fragment — the ohlc_gaps pattern axis store
--   px_vol_table: fragment — the (vol_state, px_speed) axis store
--   amt_select: fragment — the amt_ratio select expression
--   amt_joins: fragment — the amt_ratio join clauses
        WITH req(code) AS (
            SELECT unnest({{codes}}::text[])
        )
        SELECT sub.*
        FROM req
        CROSS JOIN LATERAL (
            WITH don AS (
                SELECT e.code,
                       e.date,
                       max(e.today_close)::float8 AS price,
                       {{level_cols}}
                FROM {{rf_estimate_table}} e
                WHERE e.sec_type = {{sec_type_code}}
                  AND e.code = req.code
                  AND e.method IN ({{method_codes}})
                GROUP BY e.code, e.date
            )
            SELECT d.code,
                   extract(epoch from d.date)::float8 AS date,
                   d.price,
                   v.pe::float8 AS pe,
                   {{outer_level_cols}},
                   g.pattern,
                   p.vol_state::float8 AS vol_state,
                   p.px_speed::float8 AS px_speed,
                   {{amt_select}}
            FROM don d
            LEFT JOIN stats.index_valuation v
                   ON v.code = req.code AND v.date = d.date
            LEFT JOIN {{pattern_table}} g
                   ON g.sec_type = {{sec_type_code}}
                  AND g.code = req.code AND g.date = d.date
            LEFT JOIN {{px_vol_table}} p
                   ON p.sec_type = {{sec_type_code}}
                  AND p.code = req.code AND p.date = d.date
            {{amt_joins}}
            ORDER BY d.date ASC
        ) sub
        ORDER BY sub.code, sub.date ASC
