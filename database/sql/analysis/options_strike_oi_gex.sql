-- ----------------------------------------------------------------------------
-- options_strike_oi_gex — the per-strike OPEN-INTEREST-WALL and GAMMA-
-- EXPOSURE profile of each underlying's option chain, one row per
-- (underlying_code, date, strike_price). The base data behind the headline
-- table analysis.options_wall_gex_stats; date + strike granular, no FK to
-- options_expiry_identity.
--
-- TWO SCOPES RIDE ONE ROW (named in the columns):
--   OI wall (the *_45d columns) — open interest summed over the NEAR-TERM
--     expiries, days_to_expiry <= 45 calendar days (the wall window: the
--     strikes whose standing contracts sit closest to expiry carry the
--     hedging that pins or resists spot).
--   GEX (the *_gex columns) — the WHOLE chain, every listed expiry, the
--     standard dealer gamma-exposure scope.
--
-- DEFINITIONS (the 2026-12-09 options-walls statistical guide):
--   call_oi_45d / put_oi_45d   Σ open_interest over the <= 45-DTE contracts
--                              of the strike on that side (contracts).
--   net_oi_45d                 call_oi_45d - put_oi_45d.
--   *_delta_1d                 today's value minus the value at the SAME
--                              strike on the underlying's PREVIOUS session
--                              (a session on which the strike had no
--                              near-term contract leaves NULL — never a
--                              stale older row). Rising OI at a wall = the
--                              level is being defended; falling OI = the
--                              wall is rolling away.
--   call_gex / put_gex         Σ open_interest * gamma * contract
--                              multiplier * spot over ALL expiries of the
--                              strike: call_gex positive, put_gex NEGATIVE
--                              (the dealer sign convention — customers buy
--                              puts / sell calls, so put gamma leaves
--                              dealers short). Units: underlying value
--                              (yuan) of delta change per 1-unit move of
--                              spot; per 1% move = value * spot * 0.01.
--                              Multiplier: CFFEX index options 100 yuan per
--                              index point; ETF options the 10,000-share
--                              contract unit.
--   net_gex                    call_gex + put_gex (signed). A positive net
--                              pins (dealers dampen moves); a negative net
--                              amplifies.
--
-- UNITS: strike_price in the RAW strike scale of stats.options_strike (CFFEX
-- index points; ETF venues the x1000 厘 naming scale). gamma is
-- stats.options_greeks.gamma (per underlying unit). SSE rows: the SSE
-- publishes no per-contract open interest — stats.options_volume_oi carries
-- an accumulated-VOLUME estimator there (builds.options.sse
-- chain_open_interest), so the SSE OI columns are volume-by-strike, not
-- standing positions, and *_delta_1d is that session's volume by
-- construction.
--
-- SETTLED SESSIONS ONLY: a (underlying, date) is written once its
-- settlement prices have landed (stats.options_settlement.settle > 0 —
-- the vol-index pipeline's validity). An exchange's freshly listed
-- session carries OI before its EOD file lands (SSE's listing-only rows:
-- OI off the pre-close estimator, no settle, no greeks), and stored rows
-- are never rewritten, so such a session waits until it has settled.
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each underlying's per-strike option positioning profile — call, put and net open interest across the near-term 45-day expiries with their day-over-day change, and the whole-chain gamma exposure (GEX) per strike, signed positive for calls and negative for puts.
-- tags: options, 期权, open interest, 持仓量, wall, 墙, call wall, 认购墙, put wall, 认沽墙, net oi, 净持仓, gamma exposure, gex, 伽马暴露, gamma wall, 伽马墙, dealer positioning, 做市商对冲, pinning, 钉住, strike, 行权价

CREATE TABLE IF NOT EXISTS analysis.options_strike_oi_gex (
    date                      DATE          NOT NULL,
    underlying_code           TEXT          NOT NULL,
    strike_price              NUMERIC(18,4) NOT NULL,   -- RAW strike units (index points / x1000 厘)

    call_oi_45d               NUMERIC(18,2),  -- Σ OI of the <= 45-DTE calls at the strike
    put_oi_45d                NUMERIC(18,2),  -- Σ OI of the <= 45-DTE puts at the strike
    net_oi_45d                NUMERIC(18,2),  -- call_oi_45d - put_oi_45d
    call_oi_45d_delta_1d      NUMERIC(18,2),  -- vs the same strike on the previous session
    put_oi_45d_delta_1d       NUMERIC(18,2),
    net_oi_45d_delta_1d       NUMERIC(18,2),

    call_gex                  NUMERIC(24,4),  -- whole chain, positive
    put_gex                   NUMERIC(24,4),  -- whole chain, NEGATIVE
    net_gex                   NUMERIC(24,4),  -- call_gex + put_gex

    CONSTRAINT pk_options_strike_oi_gex
        PRIMARY KEY (underlying_code, date, strike_price)
) PARTITION BY HASH (underlying_code);

-- Native hash partitions (8) keyed on underlying_code — the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p07.
SELECT public.create_hash_partitions('analysis', 'options_strike_oi_gex', 8);

COMMENT ON TABLE  analysis.options_strike_oi_gex IS 'Per-strike option positioning profile: per (underlying_code, date, strike_price) the near-term open-interest wall (call_oi_45d / put_oi_45d / net_oi_45d = Σ open interest over the expiries with days_to_expiry <= 45, plus the day-over-day change at the SAME strike) and the whole-chain gamma exposure (call_gex / put_gex / net_gex = Σ open_interest * gamma * contract multiplier * spot over every expiry; puts negative). strike_price in the RAW strike scale of stats.options_strike. SSE rows ride the accumulated-volume OI estimator (volume-by-strike, not standing positions). Settled sessions only (settle > 0) — a freshly listed session waits for its EOD file. PK (underlying_code, date, strike_price); no FK. Built by analysis.options; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.options_strike_oi_gex.strike_price        IS 'Strike in the RAW scale of stats.options_strike (CFFEX: index points; ETF venues: the x1000 厘 naming scale).';
COMMENT ON COLUMN analysis.options_strike_oi_gex.call_oi_45d         IS 'Σ open_interest of the strike''s calls with days_to_expiry <= 45 (the wall window), contracts. NULL when the strike has no near-term contract.';
COMMENT ON COLUMN analysis.options_strike_oi_gex.put_oi_45d          IS 'Σ open_interest of the strike''s puts with days_to_expiry <= 45, contracts.';
COMMENT ON COLUMN analysis.options_strike_oi_gex.net_oi_45d          IS 'call_oi_45d - put_oi_45d: positive = call-dominated strike, negative = put-dominated.';
COMMENT ON COLUMN analysis.options_strike_oi_gex.call_oi_45d_delta_1d IS 'call_oi_45d minus its value at the SAME strike on the underlying''s previous session; NULL when the strike had no near-term contract then (never a stale older row).';
COMMENT ON COLUMN analysis.options_strike_oi_gex.put_oi_45d_delta_1d  IS 'put_oi_45d minus its value at the same strike on the previous session (NULL as above).';
COMMENT ON COLUMN analysis.options_strike_oi_gex.net_oi_45d_delta_1d  IS 'net_oi_45d minus its value at the same strike on the previous session.';
COMMENT ON COLUMN analysis.options_strike_oi_gex.call_gex            IS 'Whole chain: Σ open_interest * gamma * contract multiplier * spot over every expiry of the strike (CFFEX 100 yuan per index point, ETF options the 10,000-share unit) — positive.';
COMMENT ON COLUMN analysis.options_strike_oi_gex.put_gex             IS 'Same gamma exposure of the strike''s puts over every expiry, NEGATIVE (the dealer sign convention: put gamma leaves dealers short).';
COMMENT ON COLUMN analysis.options_strike_oi_gex.net_gex             IS 'call_gex + put_gex (signed). Positive = dealers dampen moves around the strike (pinning); negative = hedging amplifies moves.';

INSERT INTO analysis.analysis_identity (name, detail_name, summary_name, last_run_datetime, description) VALUES
    ('options_strike_oi_gex', 'options_strike_oi_gex', NULL, NOW(),
     'Per-strike option positioning profile: per (underlying_code, date, strike_price) the near-term open-interest wall (call_oi_45d / put_oi_45d / net_oi_45d = Σ open interest over the expiries with days_to_expiry <= 45, plus the day-over-day change at the SAME strike) and the whole-chain gamma exposure (call_gex / put_gex / net_gex = Σ open_interest * gamma * contract multiplier * spot over every expiry; puts negative). strike_price in the RAW strike scale of stats.options_strike. SSE rows ride the accumulated-volume OI estimator. PK (underlying_code, date, strike_price), no FK. Built by analysis.options; all INSERTs in Python per project rule.')
ON CONFLICT (name) DO UPDATE SET
    detail_name       = EXCLUDED.detail_name,
    summary_name      = EXCLUDED.summary_name,
    last_run_datetime = NOW(),
    description       = EXCLUDED.description;
