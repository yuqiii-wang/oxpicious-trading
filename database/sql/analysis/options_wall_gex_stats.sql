-- ----------------------------------------------------------------------------
-- options_wall_gex_stats — the headline OPEN-INTEREST WALL and GAMMA-
-- EXPOSURE statistics of each underlying's option chain, one row per
-- (underlying_code, date). The per-strike base data lives in
-- analysis.options_strike_oi_gex; this table is its daily reading:
-- where the call / put walls sit, how far they are from spot (normalized
-- so underlyings and dates compare), whether they are being built or
-- abandoned, and the chain's net gamma exposure. Date-granular, no FK.
--
-- DEFINITIONS (the 2026-12-09 options-walls statistical guide):
--   call_wall_strike / put_wall_strike
--       the near-term (days_to_expiry <= 45) strike holding the largest
--       call OI (the CALL WALL — upside resistance) and the largest put
--       OI (the PUT WALL — downside support); ties go to the lower strike.
--   call_wall_oi / put_wall_oi   the standing OI of that wall (contracts).
--   call_wall_dist_pct           (call_wall_strike - spot) / spot * 100 —
--                                the normalized wall distance. A wall within
--                                ~0.5-1.0% of spot is the guide's stall
--                                zone: price slows unless a catalyst breaks
--                                it.
--   put_wall_dist_pct            (spot - put_wall_strike) / spot * 100 — the
--                                same away-from-spot sign convention as
--                                analysis.options_walls.gap_pct: POSITIVE =
--                                the wall still lies ahead of spot, NEGATIVE =
--                                spot closed beyond it (breached).
--   *_oi_delta_1d / *_oi_chg_pct_1d
--       the wall strike's OI change vs the SAME strike on the previous
--       session (contracts, and % of the prior level). Rising = the level
--       is defended; falling = positions are closed or rolled away,
--       clearing the path.
--   call_gex / put_gex / net_gex
--       Σ over every strike and expiry of open_interest * gamma * contract
--       multiplier * spot (puts NEGATIVE); net_gex = call_gex + put_gex.
--       Units: underlying value (yuan) of delta change per 1-unit spot
--       move. A high positive net suppresses volatility (dealers fade
--       moves); a negative net has dealers selling into drops and buying
--       rallies — accelerating breakouts.
--   gamma_wall_strike / gamma_wall_gex / gamma_wall_dist_pct
--       the strike carrying the largest |net_gex| (the gamma PIN — the
--       level dealers' hedging pulls spot toward), its signed net GEX, and
--       (strike - spot) / spot * 100 (signed: positive = the pin sits
--       above spot).
--   n_strikes_45d               strikes holding any near-term OI.
--   spot                        the underlying close in analysis.options_spot_daily
--                               units (CFFEX index points; ETF venues the
--                               x1000 厘 scale — the strikes' own scale).
--
-- LITERAL ARGMAX, NO MONEYNESS FILTER: the wall is the plain largest
-- near-term OI of its side. The guide's reading (a wall within a few
-- percent of spot = resistance / support) presumes the wall lies near
-- the money; on some chains the largest standing OI sits on a far
-- out-of-the-money strike — the 2026-12-09 study found it often on the
-- SZSE ETF chains, where a new monthly series' deep-OTM calls carry
-- the heaviest positions — and the literal wall then reads tens of
-- percent away. This table keeps the guide's definition and stores the
-- distance: a far wall is screened by call_wall_dist_pct /
-- put_wall_dist_pct, and analysis.options_strike_oi_gex holds the whole
-- per-strike profile for a moneyness-filtered reading.
--
-- The dealer lens behind the GEX signs is an ASSUMPTION (customers buy
-- puts / sell calls); the stored quantities are observable. SSE rows ride
-- the accumulated-volume OI estimator of stats.options_volume_oi (the SSE
-- publishes no per-contract open interest) — see options_strike_oi_gex.
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each underlying's daily option-wall and gamma-exposure reading — the call and put wall strikes of the near-term expiries with their normalized distance from spot and day-over-day OI change, plus the whole chain's net gamma exposure and the gamma pin strike.
-- tags: options, 期权, wall, 墙, call wall, 认购墙, put wall, 认沽墙, resistance, 阻力, support, 支撑, wall distance, 墙距离, open interest change, 持仓变化, rolling, 移仓, gamma exposure, gex, 伽马暴露, net gex, 净伽马, gamma wall, 伽马墙, pinning, 钉住, volatility suppression, 抑制波动

CREATE TABLE IF NOT EXISTS analysis.options_wall_gex_stats (
    date                      DATE          NOT NULL,
    underlying_code           TEXT          NOT NULL,

    spot                      NUMERIC(18,4),  -- underlying close, RAW units (index points / x1000 厘 — the strikes' scale)

    call_wall_strike          NUMERIC(18,4),  -- largest near-term (<= 45 DTE) call OI — upside resistance
    call_wall_oi              NUMERIC(18,2),
    put_wall_strike           NUMERIC(18,4),  -- largest near-term put OI — downside support
    put_wall_oi               NUMERIC(18,2),
    call_wall_dist_pct        NUMERIC(10,4),  -- (call_wall_strike - spot) / spot * 100
    put_wall_dist_pct         NUMERIC(10,4),  -- (spot - put_wall_strike) / spot * 100 (< 0 = breached)
    call_wall_oi_delta_1d     NUMERIC(18,2),  -- the wall strike's OI vs the previous session
    call_wall_oi_chg_pct_1d   NUMERIC(10,4),  -- delta / |prior OI| * 100
    put_wall_oi_delta_1d      NUMERIC(18,2),
    put_wall_oi_chg_pct_1d    NUMERIC(10,4),

    net_gex                   NUMERIC(24,4),  -- whole chain: call_gex + put_gex (signed)
    call_gex                  NUMERIC(24,4),  -- whole chain, positive
    put_gex                   NUMERIC(24,4),  -- whole chain, NEGATIVE
    gamma_wall_strike         NUMERIC(18,4),  -- the strike with the largest |net per-strike GEX| — the gamma pin
    gamma_wall_gex            NUMERIC(24,4),  -- its signed net GEX
    gamma_wall_dist_pct       NUMERIC(10,4),  -- (strike - spot) / spot * 100 (+ = pin above spot)

    n_strikes_45d             INTEGER,        -- strikes holding any near-term OI

    CONSTRAINT pk_options_wall_gex_stats
        PRIMARY KEY (underlying_code, date)
) PARTITION BY HASH (underlying_code);

-- Native hash partitions (8) keyed on underlying_code — the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p07.
SELECT public.create_hash_partitions('analysis', 'options_wall_gex_stats', 8);

COMMENT ON TABLE  analysis.options_wall_gex_stats IS 'Daily option-wall and gamma-exposure reading per (underlying_code, date), summarized from analysis.options_strike_oi_gex: call_wall_strike / put_wall_strike = the near-term (days_to_expiry <= 45) strikes holding the largest call / put open interest with their OI; call_wall_dist_pct = (call_wall_strike - spot) / spot * 100 and put_wall_dist_pct = (spot - put_wall_strike) / spot * 100 (the away-from-spot sign: negative = breached); the wall strikes'' OI change vs the previous session (absolute and %); call_gex / put_gex / net_gex = Σ open_interest * gamma * contract multiplier * spot over the whole chain (puts negative); gamma_wall_strike = the strike with the largest |net GEX| (the pin). SSE rows ride the accumulated-volume OI estimator. PK (underlying_code, date); no FK (date-granular). Built by analysis.options; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.options_wall_gex_stats.spot                  IS 'Underlying close in analysis.options_spot_daily units — CFFEX index points, ETF venues the x1000 厘 scale (the strikes'' own scale).';
COMMENT ON COLUMN analysis.options_wall_gex_stats.call_wall_strike      IS 'The near-term (<= 45 DTE) strike holding the largest call open interest — the CALL WALL (upside resistance); ties go to the lower strike. RAW strike units. Literal argmax with no moneyness filter: when the largest OI sits far out of the money (common on the SZSE ETF chains) the wall reads tens of percent from spot — screen by call_wall_dist_pct.';
COMMENT ON COLUMN analysis.options_wall_gex_stats.call_wall_oi          IS 'call_oi_45d of the call-wall strike (contracts).';
COMMENT ON COLUMN analysis.options_wall_gex_stats.put_wall_strike       IS 'The near-term strike holding the largest put open interest — the PUT WALL (downside support). RAW strike units. Literal argmax with no moneyness filter: a far out-of-the-money wall reads tens of percent from spot — screen by put_wall_dist_pct.';
COMMENT ON COLUMN analysis.options_wall_gex_stats.put_wall_oi           IS 'put_oi_45d of the put-wall strike (contracts).';
COMMENT ON COLUMN analysis.options_wall_gex_stats.call_wall_dist_pct    IS '(call_wall_strike - spot) / spot * 100 — the normalized distance of the call wall (the guide''s stall zone is roughly 0.5-1.0%).';
COMMENT ON COLUMN analysis.options_wall_gex_stats.put_wall_dist_pct     IS '(spot - put_wall_strike) / spot * 100 — positive while the put wall lies below spot, negative once spot closed beyond it (breached).';
COMMENT ON COLUMN analysis.options_wall_gex_stats.call_wall_oi_delta_1d IS 'The call-wall strike''s call_oi_45d minus its value at the SAME strike on the previous session; NULL when the strike had no near-term contract then.';
COMMENT ON COLUMN analysis.options_wall_gex_stats.call_wall_oi_chg_pct_1d IS 'call_wall_oi_delta_1d / |previous-session OI at that strike| * 100.';
COMMENT ON COLUMN analysis.options_wall_gex_stats.put_wall_oi_delta_1d  IS 'The put-wall strike''s put_oi_45d minus its previous-session value at the same strike.';
COMMENT ON COLUMN analysis.options_wall_gex_stats.put_wall_oi_chg_pct_1d IS 'put_wall_oi_delta_1d / |previous-session OI at that strike| * 100.';
COMMENT ON COLUMN analysis.options_wall_gex_stats.net_gex               IS 'Whole-chain net gamma exposure: call_gex + put_gex (put_gex is negative). Positive = dealers dampen moves; negative = hedging amplifies them. Underlying value of delta change per 1-unit spot move.';
COMMENT ON COLUMN analysis.options_wall_gex_stats.call_gex              IS 'Σ open_interest * gamma * contract multiplier * spot over every call of the chain (positive).';
COMMENT ON COLUMN analysis.options_wall_gex_stats.put_gex               IS 'Σ open_interest * gamma * contract multiplier * spot over every put of the chain, NEGATIVE (the dealer sign convention).';
COMMENT ON COLUMN analysis.options_wall_gex_stats.gamma_wall_strike     IS 'The strike carrying the largest |net per-strike GEX| over the whole chain — the gamma PIN dealers'' hedging pulls spot toward. RAW strike units.';
COMMENT ON COLUMN analysis.options_wall_gex_stats.gamma_wall_gex         IS 'The signed net GEX of gamma_wall_strike (positive = call-driven pin, negative = put-driven).';
COMMENT ON COLUMN analysis.options_wall_gex_stats.gamma_wall_dist_pct   IS '(gamma_wall_strike - spot) / spot * 100 — signed: positive when the pin sits above spot.';
COMMENT ON COLUMN analysis.options_wall_gex_stats.n_strikes_45d         IS 'Number of strikes holding any near-term (<= 45 DTE) open interest on the date.';

INSERT INTO analysis.analysis_identity (name, detail_name, summary_name, last_run_datetime, description) VALUES
    ('options_wall_gex_stats', 'options_wall_gex_stats', NULL, NOW(),
     'Daily option-wall and gamma-exposure reading per (underlying_code, date), summarized from analysis.options_strike_oi_gex: the near-term (<= 45 DTE) call / put wall strikes (largest call / put open interest) with their OI, normalized distance from spot (call: (strike - spot) / spot; put: (spot - strike) / spot — negative = breached) and OI change vs the previous session; call_gex / put_gex / net_gex over the whole chain (Σ open_interest * gamma * contract multiplier * spot, puts negative); gamma_wall_strike = the largest-|net GEX| strike (the pin). SSE rows ride the accumulated-volume OI estimator. PK (underlying_code, date), no FK. Built by analysis.options; all INSERTs in Python per project rule.')
ON CONFLICT (name) DO UPDATE SET
    detail_name       = EXCLUDED.detail_name,
    summary_name      = EXCLUDED.summary_name,
    last_run_datetime = NOW(),
    description       = EXCLUDED.description;
