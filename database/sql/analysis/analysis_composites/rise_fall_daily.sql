-- ============================================================================
--  Rise/Fall Asymmetry — per-day trailing-window GAUGES (speed + extent).
--
--  Table: analysis_composites.rise_fall_daily
--    PK: (sec_type, code, date)
--
--  WHAT IT STORES
--    One row per security per trading day: the trailing
--    GAUGE_WINDOW_ROWS = 252-row window (run constant) of the 2026-12-18
--    speed/extent study's gauge set, over the legs CONFIRMED by the
--    row's date (confirmed legs are immutable — every stored row is
--    reproducible under incremental rebuilds):
--      SPEED — speed_ratio (median rise / |fall| leg speed bp/day), the
--        two medians + durations, er_rise/er_fall/er_ratio (direction-
--        split Kaufman path efficiency — the literature's open gap,
--        measured here), sigma_speed_ratio (leg amplitude in sigma units
--        per direction), tte_rise/tte_fall (time-to-extreme: where the
--        adverse extreme lands in the leg — the front-loading read);
--      EXTENT — amp_ratio (median rise / |fall| amplitude %),
--        sigma_extent_ratio (sigma-unit amplitude ratio),
--        pivot_pos_rise/pivot_pos_fall (the pivots' positions inside the
--        trailing 120-row close range — rises stall short of the high,
--        falls reach the low), dwell_high/dwell_low on the 60d and 252d
--        close ranges (share of window days in the range's top/bottom
--        20% — the time-near-extreme read), days_since_high/low_60
--        (extreme freshness at the row's own date), recovery_ratio /
--        retrace_ratio (consecutive-leg amplitude ratios — does the rise
--        recover more of the fall than the fall retraces of the rise),
--        med MAE per side;
--      RELIEF — relief_rate, retracement_frac, relief_early_share (the
--        fall's internal rebound structure);
--      own-history percentile ranks (trailing 1260 rows, the 5y cap) of
--      the headline gauges + the write-time speed_state / relief_state
--      classifications.
--
--  EVIDENCE / NULLS
--    n_rows = the window's daily row count (>= GAUGE_MIN_ROWS = 120 else
--    the dwell/freshness columns are NULL); n_rise_legs / n_fall_legs =
--    legs completed in-window (>= MIN_LEGS_PER_SIDE = 2 per side else
--    the leg-window gauges are NULL). All NULLs are design-time (the
--    pipeline writes them), never query-time CASE.
--
--  POPULATION
--    Written alongside rise_fall_legs by
--    python -m analysis.analysis_composites --rf-only: new dates per
--    code are appended incrementally (historical rows never change —
--    confirmed legs are immutable); --force purges + rebuilds the
--    scope.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Per-day trailing-252-row Rise/Fall Asymmetry gauges — speed (leg-speed ratio, direction-split path efficiency, sigma-velocity, front-loading) and extent (amplitude ratio, pivot range position, dwell near range extremes, extreme freshness, recovery/retrace ratios) of rise vs fall, with own-history percentile ranks and state classifications.
-- tags: rise/fall asymmetry, 涨跌不对称, speed ratio, 速度比, efficiency, 效率, range position, 区间位置, dwell, 驻留, percentile, 分位

DROP TABLE IF EXISTS analysis_composites.rise_fall_daily;

CREATE TABLE IF NOT EXISTS analysis_composites.rise_fall_daily (
    sec_type                          SMALLINT      NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    code                              TEXT          NOT NULL,
    date                              DATE          NOT NULL,

    -- ---- evidence ------------------------------------------------------
    n_rows                            SMALLINT,
    n_rise_legs                       SMALLINT,
    n_fall_legs                       SMALLINT,

    -- ---- SPEED: leg-window gauges --------------------------------------
    -- Median rise-leg speed_bp / median |fall-leg speed_bp| over the
    -- window's legs. >1 = rises travel faster.
    speed_ratio                       NUMERIC(10,4),
    dur_ratio                         NUMERIC(10,4),
    med_rise_speed_bp                 NUMERIC(12,4),
    med_fall_speed_bp                 NUMERIC(12,4),
    med_rise_days                     NUMERIC(8,2),
    med_fall_days                     NUMERIC(8,2),
    -- Direction-split path efficiency (median er per side + ratio).
    er_rise                           NUMERIC(8,4),
    er_fall                           NUMERIC(8,4),
    er_ratio                          NUMERIC(10,4),
    -- Leg amplitude in sigma units: median rise sigma_ext / median fall
    -- sigma_ext.
    sigma_speed_ratio                 NUMERIC(10,4),
    -- Time-to-extreme medians per side (0..1): where the adverse
    -- extreme lands in the leg — the front-loading read.
    tte_rise                          NUMERIC(6,4),
    tte_fall                          NUMERIC(6,4),

    -- ---- EXTENT: leg-window gauges -------------------------------------
    -- Median rise |chg_pct| / median fall |chg_pct| over the window.
    amp_ratio                         NUMERIC(10,4),
    -- sigma_ext ratio: median rise / median fall sigma-unit amplitude.
    sigma_extent_ratio                NUMERIC(10,4),
    -- The pivots' positions inside the trailing 120-row close range
    -- (medians per side): rises stall short of the range high, falls
    -- reach the range low.
    pivot_pos_rise                    NUMERIC(6,4),
    pivot_pos_fall                    NUMERIC(6,4),
    -- Consecutive-leg amplitude ratios (medians): how much of the fall
    -- the next rise recovers vs how much of the rise the next fall
    -- retraces.
    recovery_ratio                    NUMERIC(10,4),
    retrace_ratio                     NUMERIC(10,4),
    med_mae_rise                      NUMERIC(10,4),
    med_mae_fall                      NUMERIC(10,4),

    -- ---- EXTENT: daily range reads (trailing 252-row window of the
    -- close's own range position) ----------------------------------------
    -- Share of window days with the close in the range's top / bottom
    -- 20% (range = trailing 60-row / 252-row close range).
    dwell_high_60                     NUMERIC(6,4),
    dwell_low_60                      NUMERIC(6,4),
    dwell_high_252                    NUMERIC(6,4),
    dwell_low_252                     NUMERIC(6,4),
    -- Extreme freshness at the row's own date: trading days since the
    -- 60-row close high / low was last touched (0 = a new extreme).
    days_since_high_60                SMALLINT,
    days_since_low_60                 SMALLINT,

    -- ---- RELIEF: the fall's internal rebound structure -----------------
    relief_rate                       NUMERIC(8,4),
    retracement_frac                  NUMERIC(8,4),
    relief_early_share                NUMERIC(6,4),

    -- ---- own-history percentile ranks (trailing 1260 rows, 0..1) ------
    speed_ratio_pct_rank              NUMERIC(6,4),
    dur_ratio_pct_rank                NUMERIC(6,4),
    er_ratio_pct_rank                 NUMERIC(6,4),
    sigma_speed_ratio_pct_rank        NUMERIC(6,4),
    amp_ratio_pct_rank                NUMERIC(6,4),
    sigma_extent_ratio_pct_rank       NUMERIC(6,4),
    pivot_pos_fall_pct_rank           NUMERIC(6,4),
    dwell_low_60_pct_rank             NUMERIC(6,4),
    recovery_ratio_pct_rank           NUMERIC(6,4),

    -- ---- write-time classifications (static.label_dim) ----------------
    -- 'rf_speed_state': 0 fall_fast (< 0.85), 1 balanced, 2 rise_fast
    -- (> 1.15) on speed_ratio.
    speed_state                       SMALLINT,
    -- 'rf_relief_state': 0 one_way (< 0.10), 1 mild_relief, 2 choppy
    -- (> 0.30) on retracement_frac.
    relief_state                      SMALLINT,

    CONSTRAINT pk_rise_fall_daily PRIMARY KEY (sec_type, code, date)
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis_composites', 'rise_fall_daily', 16);

CREATE INDEX IF NOT EXISTS idx_rise_fall_daily_sec_date
    ON analysis_composites.rise_fall_daily (sec_type, date);

COMMENT ON TABLE  analysis_composites.rise_fall_daily IS 'Rise/Fall Asymmetry composite — per-day trailing-252-row SPEED + EXTENT gauges over the legs confirmed in-window: speed_ratio (median rise / |fall| leg speed bp/day) with its two medians and durations, er_ratio (direction-split Kaufman path efficiency: |displacement|/path per leg side — the literature''s open gap), sigma_speed_ratio (sigma-unit leg amplitude ratio), tte_rise/tte_fall (time-to-extreme of the adverse extreme, 0..1 — the front-loading read), amp_ratio, sigma_extent_ratio, pivot_pos_rise/pivot_pos_fall (the pivots'' positions in the trailing 120-row close range — rises stall short of the high, falls reach the low), recovery_ratio/retrace_ratio (consecutive-leg amplitude ratios), per-side median MAE, the daily close-range dwell reads (share of window days in the 60d/252d range''s top/bottom 20%) and days_since_high/low_60 freshness, plus the relief structure (relief_rate, retracement_frac, relief_early_share), nine own-history 1260-row percentile ranks and the write-time speed_state / relief_state label codes. Rows are causal and immutable (confirmed legs only); NULL under evidence minimums (120 window rows, 2 legs/side). Built by python -m analysis.analysis_composites --rf-only.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.sec_type             IS 'Security type (static.label_dim ''sec_type'' code): 0=etf 1=index 2=stock.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.code                 IS 'Security code.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.date                 IS 'The gauge date — the trailing window''s last row (anchored at each row''s own date).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.n_rows               IS 'The window''s daily row count; below 120 (GAUGE_MIN_ROWS) the dwell/freshness columns are NULL.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.n_rise_legs          IS 'Rise legs completed in-window (confirmed by `date`, end_date in window); below 2 (MIN_LEGS_PER_SIDE) the leg-window gauges are NULL.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.n_fall_legs          IS 'Fall legs completed in-window (see n_rise_legs).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.speed_ratio          IS 'Median rise-leg speed_bp / median |fall-leg speed_bp| over the window''s legs. >1 = rises travel faster than falls (the write-time rf_speed_state classifies at 0.85/1.15).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.dur_ratio            IS 'Median fall-leg days / median rise-leg days over the window''s legs (>1 = falls drag longer).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.med_rise_speed_bp    IS 'Median rise-leg speed (bp/trading day) — speed_ratio''s numerator.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.med_fall_speed_bp    IS 'Median |fall-leg speed| (bp/trading day) — speed_ratio''s denominator.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.med_rise_days        IS 'Median rise-leg duration (trading days).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.med_fall_days        IS 'Median fall-leg duration (trading days).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.er_rise              IS 'Median rise-leg path efficiency (rise_fall_legs.er): |displacement|/path length in (0,1] — 1 = perfectly straight advance.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.er_fall              IS 'Median fall-leg path efficiency — 1 = perfectly straight decline.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.er_ratio             IS 'er_rise / er_fall — which direction travels straighter (the direction-split efficiency the published literature lacks).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.sigma_speed_ratio    IS 'Median rise-leg sigma_ext / median fall-leg sigma_ext — leg amplitude in trailing-252d sigma units, the volatility-normalized speed comparison.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.tte_rise             IS 'Median rise-leg time-to-extreme (the deepest dip''s position in the leg, 0..1) — early = front-loaded dips, late = clean trend into the high.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.tte_fall             IS 'Median fall-leg time-to-extreme (the highest bounce''s position, 0..1) — early = front-loaded relief, late = clean stair-down into the low.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.amp_ratio            IS 'Median rise |chg_pct| / median fall |chg_pct| over the window''s legs — raw amplitude asymmetry.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.sigma_extent_ratio   IS 'Median rise sigma_ext / median fall sigma_ext — the sigma-unit extent comparison (falls'' deeper sigma reach reads here).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.pivot_pos_rise       IS 'Median pivot_pos of rise legs: the pivot close''s position in the trailing 120-row close range at the pivot (0..1). The measured asymmetry: rises stall near-but-short of the range high.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.pivot_pos_fall       IS 'Median pivot_pos of fall legs — falls reach the range low (positions near 0).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.recovery_ratio       IS 'Median consecutive-leg recovery ratio: the rise''s chg / the prior fall''s |chg| (how much of the fall the rise recovers).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.retrace_ratio        IS 'Median consecutive-leg retracement ratio: the fall''s |chg| / the prior rise''s chg (how much of the rise the fall undoes).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.med_mae_rise         IS 'Median rise-leg max adverse excursion (magnitude %).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.med_mae_fall         IS 'Median fall-leg max adverse excursion (magnitude %).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.dwell_high_60        IS 'Share of the window''s days with the close in the TOP 20% of the trailing-60-row close range — time near the local high.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.dwell_low_60         IS 'Share of the window''s days with the close in the BOTTOM 20% of the trailing-60-row close range — time near the local low.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.dwell_high_252       IS 'Share of the window''s days in the top 20% of the trailing-252-row close range.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.dwell_low_252        IS 'Share of the window''s days in the bottom 20% of the trailing-252-row close range.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.days_since_high_60   IS 'Trading days since the 60-row close high was last touched at the row''s own date (0 = a new 60d close high today).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.days_since_low_60    IS 'Trading days since the 60-row close low was last touched (0 = a new 60d close low today).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.relief_rate          IS 'Relief moves >=2% per fall leg over the window''s falls (the multiple-rebound density).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.retracement_frac     IS 'Mean per-fall retracement: relief moves / |fall %| (0 = one-way declines; rf_relief_state classifies at 0.10/0.30).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.relief_early_share   IS 'Share of the window''s reliefs whose origin sits in the parent fall''s FIRST half.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.speed_ratio_pct_rank IS 'speed_ratio''s percentile within its own trailing-1260-row history at this date (0..1).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.dur_ratio_pct_rank   IS 'dur_ratio''s percentile within its own trailing-1260-row history at this date (0..1).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.er_ratio_pct_rank    IS 'er_ratio''s percentile within its own trailing-1260-row history at this date (0..1).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.sigma_speed_ratio_pct_rank IS 'sigma_speed_ratio''s percentile within its own trailing-1260-row history at this date (0..1).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.amp_ratio_pct_rank   IS 'amp_ratio''s percentile within its own trailing-1260-row history at this date (0..1).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.sigma_extent_ratio_pct_rank IS 'sigma_extent_ratio''s percentile within its own trailing-1260-row history at this date (0..1).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.pivot_pos_fall_pct_rank IS 'pivot_pos_fall''s percentile within its own trailing-1260-row history at this date (0..1).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.dwell_low_60_pct_rank IS 'dwell_low_60''s percentile within its own trailing-1260-row history at this date (0..1).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.recovery_ratio_pct_rank IS 'recovery_ratio''s percentile within its own trailing-1260-row history at this date (0..1).';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.speed_state          IS 'Write-time classification (static.label_dim ''rf_speed_state'' code): 0=fall_fast (speed_ratio < 0.85), 1=balanced, 2=rise_fast (> 1.15). NULL when speed_ratio is NULL.';
COMMENT ON COLUMN analysis_composites.rise_fall_daily.relief_state         IS 'Write-time classification (static.label_dim ''rf_relief_state'' code): 0=one_way (retracement_frac < 0.10), 1=mild_relief, 2=choppy (> 0.30). NULL when retracement_frac is NULL.';
