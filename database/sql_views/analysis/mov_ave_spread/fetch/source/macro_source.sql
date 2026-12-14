-- mov_ave_spread source fetch (macro) — per-(series code, date) OHLC rows
-- for a caller-supplied macro universe: stats.macro_basic_stats (the
-- global macro daily family — Au99.99, Ag99.99, GC, SI, NG, CL, BTC, ETH),
-- stats.us_index (the US headline trio + the dollar index SPX / IXIC /
-- DJI / DXY), stats.us_treasury as the single 'ust' series (the
-- curve's us_10y — the global risk-free benchmark — is the series' price;
-- its open/high/low are NULL, a yield curve has no intraday range here),
-- stats.us_short_rate as the 'sofr' / 'iorb' series (same NULL-range
-- shape), and the CN macro series through stats.v_cn_macro_series (the
-- PBoC policy side — omo_rate, lpr_1y, repo_cumulative …: close = the
-- series level, a rate or an amount; rows on observation dates only).
-- No trading_amount: macro quote units (CNY/克, USD/ozt, USD, pts, %, 亿元)
-- are not CNY turnover, so the trading-amount MA / market-share machinery
-- stays NULL for the scope. No tech_stats table — the MA/EMA columns are
-- derived in-pipeline after the load (the industry branch's path).
-- Feeds analysis.mov_ave_spread.fetch_source_data (the pipeline's
-- source frame).
-- args:
--   codes: value text[] — the active macro codes to fetch (bound
--          most-important-first by order_codes_or_sorted_async)
            SELECT
                b.code,
                extract(epoch from b.date)::float8 AS date,
                b.close::float8 AS price,
                b.open::float8  AS open,
                b.low::float8   AS low,
                b.high::float8  AS high,
                NULL::float8    AS trading_amount,
                FALSE           AS is_ohl_estimated
            FROM stats.macro_basic_stats b
            WHERE b.code = ANY({{codes}}::text[])
              AND b.close IS NOT NULL
            UNION ALL
            SELECT
                u.code,
                extract(epoch from u.date)::float8 AS date,
                u.close::float8 AS price,
                u.open::float8  AS open,
                u.low::float8   AS low,
                u.high::float8  AS high,
                NULL::float8    AS trading_amount,
                FALSE           AS is_ohl_estimated
            FROM stats.us_index u
            WHERE u.code = ANY({{codes}}::text[])
              AND u.close IS NOT NULL
            UNION ALL
            SELECT
                'ust'           AS code,
                extract(epoch from t.date)::float8 AS date,
                t.us_10y::float8 AS price,
                NULL::float8    AS open,
                NULL::float8    AS low,
                NULL::float8    AS high,
                NULL::float8    AS trading_amount,
                FALSE           AS is_ohl_estimated
            FROM stats.us_treasury t
            WHERE 'ust' = ANY({{codes}}::text[])
              AND t.us_10y IS NOT NULL
            UNION ALL
            SELECT
                'sofr'          AS code,
                extract(epoch from r.date)::float8 AS date,
                r.sofr::float8  AS price,
                NULL::float8    AS open,
                NULL::float8    AS low,
                NULL::float8    AS high,
                NULL::float8    AS trading_amount,
                FALSE           AS is_ohl_estimated
            FROM stats.us_short_rate r
            WHERE 'sofr' = ANY({{codes}}::text[])
              AND r.sofr IS NOT NULL
            UNION ALL
            SELECT
                'iorb'          AS code,
                extract(epoch from r.date)::float8 AS date,
                r.iorb::float8  AS price,
                NULL::float8    AS open,
                NULL::float8    AS low,
                NULL::float8    AS high,
                NULL::float8    AS trading_amount,
                FALSE           AS is_ohl_estimated
            FROM stats.us_short_rate r
            WHERE 'iorb' = ANY({{codes}}::text[])
              AND r.iorb IS NOT NULL
            UNION ALL
            SELECT
                s.code,
                extract(epoch from s.date)::float8 AS date,
                s.close::float8 AS price,
                s.open::float8  AS open,
                s.low::float8   AS low,
                s.high::float8  AS high,
                NULL::float8    AS trading_amount,
                FALSE           AS is_ohl_estimated
            FROM stats.v_cn_macro_series s
            WHERE s.code = ANY({{codes}}::text[])
            ORDER BY code, date ASC
