-- ============================================================================
--  Rise/Fall Asymmetry — confirmed swing LEGS (speed + extent measures).
--
--  Table: analysis_composites.rise_fall_legs
--    PK: (sec_type, code, start_date)
--
--  WHAT IT STORES
--    The price path of one security segmented into alternating RISE / FALL
--    legs by a close-based zigzag (a leg's pivot is confirmed once the
--    close reverses >= REVERSAL_PCT off the running extreme), one row per
--    leg with the SPEED and EXTENT measurements of the 2026-12-18
--    speed/extent study:
--      speed   — chg_pct / days / speed_bp (bp per trading day), er
--                (Kaufman-style efficiency: |displacement| / path length
--                in [0,1] — how STRAIGHT the leg travelled), sigma_ext
--                (amplitude in sigma units: |chg| / trailing-252-row std
--                of daily close returns at the pivot), tte (time-to-
--                extreme: where the leg's ADVERSE extreme lands, 0 = leg
--                start, 1 = pivot — falls' bounce position / rises' dip
--                position, the front-loading read);
--      extent  — pivot_pos (the pivot close's position inside the
--                trailing 120-row CLOSE range, 0 at the low / 1 at the
--                high — do rises stall short of the range high while
--                falls reach the range low), mae_pct (max adverse
--                excursion within the leg), the relief metrics (the
--                >=2% moves against the leg: count / total / max /
--                median days / first-half share / retracement fraction).
--
--  PREREQUISITES (the 2026-12-18 study)
--    ma-spread (analysis.mov_ave_spread) carries the adjacent per-day
--    machinery (roof_and_floor_lines rise/fall slopes off window
--    extremes, mov_ave_high_low INTRADAY range_pos + days_since, the
--    roof_floor_rebounds extreme audit) — this table adds the leg-level
--    segmentation + per-leg speed/extent measures no existing table
--    carries. Range measures here are CLOSE-based (the composite is a
--    close-series analysis; mov_ave_high_low carries the intraday
--    variants).
--
--  LEG SEMANTICS
--    Confirmed legs are immutable under later data — incremental runs
--    only append/extend. The LAST leg of every code is PROVISIONAL
--    (confirm_date NULL): its pivot can still move; it is recomputed on
--    every run and the diff-write replaces it.
--
--  SOURCE
--    stats.v_index_daily / stats.etf_basic_stats(+etf_adjustment) /
--    stats.stock_basic_stats — close series (ETF adjusted close —
--    COALESCE(adj_close, close); index/stock raw; the ma-spread source
--    convention).
--
--  POPULATION
--    python -m analysis.analysis_composites --rf-only
--      incremental: per code whose source frontier moved — legs
--      recomputed wholesale for the code and diff-written; gauges
--      (rise_fall_daily) fill the new dates.
--      --force: purge the scope (sec_type[/codes]) then rebuild.
--      --sec-type / --codes scope the run (CodeScope).
--
--  Register in analysis.analysis_identity
--  (name='rise_fall_asymmetry', summary_name='rise_fall_legs').
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Confirmed rise/fall swing legs of a security's close path (zigzag segmentation) with per-leg speed (bp/day, efficiency, sigma units, front-loading) and extent (pivot range position, adverse excursion, relief-rally) measures — the Rise/Fall Asymmetry composite's leg events.
-- tags: rise/fall asymmetry, 涨跌不对称, zigzag, swing leg, 摆动腿, speed, 速度, efficiency, 效率, extent, 幅度, rebound, 反弹

DROP TABLE IF EXISTS analysis_composites.rise_fall_legs;

CREATE TABLE IF NOT EXISTS analysis_composites.rise_fall_legs (
    sec_type                          SMALLINT      NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    code                              TEXT          NOT NULL,
    start_date                        DATE          NOT NULL,

    -- leg direction (static.label_dim 'rf_leg_side'): 0 rise, 1 fall.
    side                              SMALLINT      NOT NULL,

    -- The leg's pivot date — the extreme close the reversal confirmed
    -- (rise leg: its highest close; fall leg: its lowest close).
    end_date                          DATE          NOT NULL,

    -- The date the >=REVERSAL_PCT reversal CONFIRMED the leg (strictly
    -- after end_date). NULL = the provisional tail leg: its pivot can
    -- still move; recomputed on every run.
    confirm_date                      DATE,

    -- ---- speed --------------------------------------------------------
    -- Leg total change %, signed (close[end]/close[start] - 1).
    chg_pct                           NUMERIC(10,4),
    -- Trading rows from start to end.
    days                              INTEGER       NOT NULL,
    -- chg_pct * 100 / days — bp per trading day, signed.
    speed_bp                          NUMERIC(12,4),
    -- Kaufman-style efficiency: |close[end] - close[start]| / sum of
    -- |daily close changes| over the leg, in (0, 1] — 1 = perfectly
    -- straight (every bar closed in the leg's direction), low = choppy
    -- path. The direction-split efficiency the literature lacks.
    er                                NUMERIC(8,4),
    -- Amplitude in sigma units: |chg_pct| / (trailing-252-row std of
    -- daily close returns at the pivot, % units; NULL under 60 returns)
    -- — how many daily-sigma the leg packs.
    sigma_ext                         NUMERIC(10,4),
    -- Time-to-extreme: the adverse extreme's position within the leg
    -- (fall: the highest bounce close; rise: the deepest dip close),
    -- 0 = at the leg start, 1 = at the pivot. Front-loading read.
    tte                               NUMERIC(6,4),

    -- ---- extent -------------------------------------------------------
    -- The pivot close's position inside the trailing 120-row CLOSE
    -- range ending at the pivot, (c - min)/(max - min) in [0, 1] — the
    -- measured asymmetry: rises stall near-but-short of the range high,
    -- falls reach the range low. NULL when the 120-row range is flat.
    pivot_pos                         NUMERIC(6,4),

    -- Relief moves >= 2% against the leg, closed by a later new leg
    -- extreme (fall: relief rallies; rise: pullbacks).
    relief_count                      INTEGER       NOT NULL DEFAULT 0,
    relief_total_pct                  NUMERIC(12,4) NOT NULL DEFAULT 0,
    relief_max_pct                    NUMERIC(10,4),
    relief_med_days                   NUMERIC(8,2),
    relief_early_share                NUMERIC(6,4),

    -- relief_total_pct / |chg_pct| (0 = one-way leg).
    retracement_frac                  NUMERIC(8,4),

    -- Max adverse excursion WITHIN the leg, magnitude % (fall: largest
    -- bounce off the running low; rise: largest dip off the running high).
    mae_pct                           NUMERIC(10,4),

    CONSTRAINT pk_rise_fall_legs PRIMARY KEY (sec_type, code, start_date)
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis_composites', 'rise_fall_legs', 16);

CREATE INDEX IF NOT EXISTS idx_rise_fall_legs_sec_end
    ON analysis_composites.rise_fall_legs (sec_type, end_date);

COMMENT ON TABLE  analysis_composites.rise_fall_legs IS 'Rise/Fall Asymmetry composite — confirmed swing legs with the speed + extent measures: the close path segmented into alternating rise/fall legs by a zigzag (a leg''s pivot is frozen once the close reverses >=5% off the running extreme), one row per (sec_type, code, start_date) carrying SPEED (change %, duration, bp/trading-day, Kaufman-style path efficiency |displacement|/path in (0,1], sigma-unit amplitude |chg|/trailing-252d return std at the pivot, time-to-extreme of the adverse extreme 0..1) and EXTENT (the pivot close''s position inside the trailing 120-row close range, relief moves >=2% against the leg with count/total/max/median-days/first-half share and the retracement fraction, in-leg max adverse excursion). The tail leg of every code is provisional (confirm_date NULL) and recomputed on every run. Close-based measures (mov_ave_high_low carries the intraday variants). ETFs on adjusted close (COALESCE(adj_close, close)), index/stock raw. Built by python -m analysis.analysis_composites --rf-only (incremental per-code / --force).';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.sec_type            IS 'Security type (static.label_dim ''sec_type'' code): 0=etf 1=index 2=stock.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.code                IS 'Security code.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.start_date          IS 'The leg''s first date = the prior alternating swing pivot''s date. Part of the PK; legs alternate so (code, start_date) is unique.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.side                IS 'Leg direction (static.label_dim ''rf_leg_side'' code): 0=rise, 1=fall.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.end_date            IS 'The leg''s pivot date — the extreme close the >=5% reversal confirmed (rise: highest close; fall: lowest close). Confirmed legs are immutable under later data.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.confirm_date        IS 'The date the >=5% reversal confirmed the leg (NULL = the provisional tail leg). Gauges read only legs with confirm_date <= the gauge date — causal.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.chg_pct             IS 'Leg total change %, signed: close[end]/close[start] - 1.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.days                IS 'Trading rows from start to end (index difference).';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.speed_bp            IS 'chg_pct * 100 / days — basis points per trading day, signed. The rise-vs-fall sharpness comparison reads rise legs'' speed_bp against fall legs''.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.er                  IS 'Kaufman-style path efficiency: |close[end]-close[start]| / sum(|daily close change|) over the leg, in (0,1]. 1 = perfectly straight; low = choppy. Computed per direction so the rise-vs-fall straightness comparison is direct (the literature''s open gap).';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.sigma_ext           IS 'Amplitude in sigma units: |chg_pct| / sigma at the pivot, where sigma is the trailing-252-row std of daily close returns ending at the pivot (NULL under 60 returns). How many daily sigmas the leg packs — falls'' deeper sigma reach reads here.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.tte                 IS 'Time-to-extreme: the ADVERSE extreme''s position within the leg (fall: the highest bounce; rise: the deepest dip), 0 = leg start, 1 = pivot. Early = front-loaded against-move; late = clean trend into the pivot.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.pivot_pos           IS 'The pivot close''s position inside the trailing 120-row CLOSE range ending at the pivot, (c-min)/(max-min) in [0,1]. The measured extent asymmetry: rises stall near-but-short of the range high while falls reach the range low.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.relief_count        IS 'Relief moves >=2% against the leg, each closed by a later new leg extreme (fall: rebound rallies; rise: pullbacks). The trailing unclosed relief belongs to the NEXT leg.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.relief_total_pct    IS 'Sum of the leg''s relief move sizes (magnitude %).';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.relief_max_pct      IS 'Largest single relief move (magnitude %). NULL when relief_count = 0.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.relief_med_days     IS 'Median relief duration in trading days. NULL when relief_count = 0.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.relief_early_share  IS 'Share of the leg''s reliefs whose origin sits in the leg''s FIRST half. NULL when relief_count = 0.';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.retracement_frac    IS 'relief_total_pct / |chg_pct| — how much of the leg''s path the against-moves retraced (0 = one-way).';
COMMENT ON COLUMN analysis_composites.rise_fall_legs.mae_pct             IS 'Max adverse excursion WITHIN the leg, magnitude % (fall: largest bounce off the running low; rise: largest dip off the running high).';

-- ----------------------------------------------------------------------------
--  Register in analysis.analysis_identity (the composite's own rows; the
--  daily-gauge DDL registers the family's detail face).
-- ----------------------------------------------------------------------------
INSERT INTO analysis.analysis_identity (name, detail_name, summary_name, last_run_datetime, description) VALUES
    ('rise_fall_asymmetry', 'rise_fall_daily', 'rise_fall_legs', NOW(),
     'Rise/Fall Asymmetry: how fast a security RISES vs how fast it FALLS, and to what extent each direction reaches toward the lows/highs — measured per the 2026-12-18 speed/extent study, no trading signals. The close path is segmented into alternating zigzag legs (pivot confirmed on a >=5% close reversal; ETF adjusted close, index/stock raw); each leg carries SPEED (bp/trading-day, Kaufman-style path efficiency, sigma-unit amplitude, time-to-extreme of the adverse extreme) and EXTENT (the pivot''s position inside the trailing 120-row close range, >=2% relief moves with count/sizes/first-half share/retracement fraction, max adverse excursion) — analysis_composites.rise_fall_legs + rise_fall_reliefs. Per day, trailing-252-row gauges over the legs completed in-window beside the close-range dwell/freshness reads (analysis_composites.rise_fall_daily): speed_ratio (median rise / |fall| leg speed), dur_ratio, er_ratio (direction-split path efficiency), sigma_speed_ratio, tte_rise/tte_fall (front-loading), amp_ratio, sigma_extent_ratio, pivot_pos_rise/pivot_pos_fall, dwell near the 60d/252d range extremes, days-since the 60d close high/low, recovery/retrace ratios, relief_rate / retracement_frac / relief_early_share, each headline with its own trailing-1260-row history percentile and the write-time speed_state / relief_state classifications. Built by python -m analysis.analysis_composites --rf-only.')
ON CONFLICT (name) DO UPDATE SET
    detail_name       = EXCLUDED.detail_name,
    summary_name      = EXCLUDED.summary_name,
    last_run_datetime = NOW(),
    description       = EXCLUDED.description;
