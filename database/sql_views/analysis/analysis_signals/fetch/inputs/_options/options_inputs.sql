-- The options signal families' (options_vix / options_wall, 2026-12-15)
-- joined long-format input frame — the sec_type's BASE OHLCV frame (one
-- row per clean-close session of the UNDERLYING; the price is the
-- response axis) with the options substrate LEFT JOINed per
-- (underlying, date):
--   analysis.options_vol_index        vol30 — the 30-day model-free
--                                     implied vol (VIX-style)
--   analysis.options_vol_index_stats  vol_z20 (the stored 20-session
--                                     z), rv20 (the 20-session
--                                     realized vol)
--   analysis.options_wall_gex_stats   call_wall / put_wall (the
--                                     largest near-term <= 45-DTE
--                                     open-interest strikes) and their
--                                     distances from spot in percent —
--                                     POSITIVE while spot sits inside
--                                     the walls, NEGATIVE once breached
--   analysis.options_bands            band_event / exit_class / dev_z —
--                                     the OI-mass corridor's fresh-cross
--                                     events (EXIT_LOW / EXIT_HIGH /
--                                     REENTER) with their exit-quality
--                                     class (FLUSH / BREAK / NOISE by
--                                     the breach depth in sigma20
--                                     units) — the 2026-12-17 wall
--                                     rules study's trading graduate
--                                     (ow_exit_flush_low) reads them
-- NULL where the options pipeline has no row that session; _vol_epoch
-- (the vol-index row's own date, NULL without a row — a boolean cannot
-- cast to a smallint in PostgreSQL) becomes the fetch's has_vol flag
-- for the sessions WITH a vol-index row (the options-valid
-- subsequence): the fetch computes every TRIGGER feature on that
-- subsequence (exactly the study's frame), while the forward blend and
-- the trend context stay on the base close grid (the trade is in the
-- underlying).
--
-- PER-CODE LATERAL shape (the volatility / rf_break precedent — see
-- _volatility/volatility_inputs.sql; chunks ride _shared.
-- fetch_lateral_input_rows). No ohlcv-boost axis columns: the options
-- families run boost OFF.
-- args:
--   codes: value text[] — the sorted requested codes ($1)
--   price_expr: fragment — the mov_ave_spread price expression
--   base_table: fragment — the sec_type's base OHLCV source
--   ohl_est_filter: fragment — the OHLC-estimated exclusion predicate
        WITH req(code) AS (
            SELECT unnest({{codes}}::text[])
        )
        SELECT sub.*
        FROM req
        CROSS JOIN LATERAL (
            SELECT b.code,
                   extract(epoch from b.date)::float8 AS date,
                   {{price_expr}}::float8 AS price,
                   extract(epoch from v.date)::float8 AS _vol_epoch,
                   v.vol_index_30d::float8 AS vol30,
                   t.vol_z_20::float8 AS vol_z20,
                   t.rv_20::float8 AS rv20,
                   g.call_wall_strike::float8 AS call_wall,
                   g.call_wall_dist_pct::float8 AS call_dist,
                   g.put_wall_strike::float8 AS put_wall,
                   g.put_wall_dist_pct::float8 AS put_dist,
                   bd.event AS band_event,
                   bd.exit_class,
                   bd.dev_z::float8 AS dev_z
            FROM {{base_table}}
            LEFT JOIN analysis.options_vol_index v
                   ON v.underlying_code = req.code AND v.date = b.date
            LEFT JOIN analysis.options_vol_index_stats t
                   ON t.underlying_code = req.code AND t.date = b.date
            LEFT JOIN analysis.options_wall_gex_stats g
                   ON g.underlying_code = req.code AND g.date = b.date
            LEFT JOIN analysis.options_bands bd
                   ON bd.underlying_code = req.code AND bd.date = b.date
            WHERE b.code = req.code
              AND b.close IS NOT NULL
              {{ohl_est_filter}}
            ORDER BY b.date ASC
        ) sub
        ORDER BY sub.code, sub.date ASC
