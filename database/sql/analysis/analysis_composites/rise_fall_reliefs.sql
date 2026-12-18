-- ============================================================================
--  Rise/Fall Asymmetry — RELIEF moves inside legs.
--
--  Table: analysis_composites.rise_fall_reliefs
--    PK: (sec_type, code, leg_start_date, start_date)
--
--  WHAT IT STORES
--    One row per relief move counted inside a leg of
--    rise_fall_legs (fall leg: a relief RALLY — a >= RELIEF_PCT = 2%
--    advance off the leg's running low that a later new low closes;
--    rise leg: a PULLBACK — a >=2% dip off the running high that a later
--    new high closes). The trailing unclosed relief belongs to the NEXT
--    leg and is never stored here. These are the "multiple rebounds in
--    falling" events the card plots as chart markers: rebound peaks
--    sold into (decaying rebound peaks = supply overhang, bear
--    continues; rising peaks = bottoming — Maheu/McCurdy/Song's
--    bear-rally component).
--
--  SEMANTICS
--    start_date = the leg-extreme the relief departs FROM (fall: the
--    local low; rise: the local high) — i.e. the relief's origin.
--    end_date   = the relief's extreme (fall: rebound peak; rise:
--    pullback trough). size_pct = |move| %; days = trading rows
--    origin -> relief extreme. first_half = the origin sits in the
--    parent leg's FIRST half (the rebound-timing gauge — A-share falls'
--    reliefs are early-biased, ~60% first-half).
--
--  POPULATION
--    Written alongside rise_fall_legs by
--    python -m analysis.analysis_composites --rf-only (the same
--    per-code walk; wholesale recompute per code + diff write).
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Relief rallies inside fall legs / pullbacks inside rise legs of the Rise/Fall Asymmetry zigzag — the multiple-rebound events with size, duration and leg-half timing.
-- tags: relief rally, 反弹, pullback, 回调, bear rally, 熊市反弹, rebound, rise/fall asymmetry, 涨跌不对称

DROP TABLE IF EXISTS analysis_composites.rise_fall_reliefs;

CREATE TABLE IF NOT EXISTS analysis_composites.rise_fall_reliefs (
    sec_type                          SMALLINT      NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock
    code                              TEXT          NOT NULL,
    leg_start_date                    DATE          NOT NULL,
    start_date                        DATE          NOT NULL,

    -- Parent leg's direction (static.label_dim 'rf_leg_side'): 0 rise
    -- (the relief is a pullback), 1 fall (the relief is a rebound
    -- rally). Denormalized from rise_fall_legs for direct queries.
    side                              SMALLINT      NOT NULL,

    -- The relief's extreme date (fall: rebound peak; rise: pullback
    -- trough).
    end_date                          DATE          NOT NULL,

    -- |Relief move| % (fall: peak/origin - 1; rise: origin/trough - 1).
    size_pct                          NUMERIC(10,4) NOT NULL,

    -- Trading rows from the origin to the relief extreme.
    days                              INTEGER       NOT NULL,

    -- TRUE when the relief's origin sits in the parent leg's FIRST half.
    first_half                        BOOLEAN       NOT NULL DEFAULT FALSE,

    CONSTRAINT pk_rise_fall_reliefs PRIMARY KEY (sec_type, code, leg_start_date, start_date)
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis_composites', 'rise_fall_reliefs', 16);

-- Index: per-code chart reads walk the PK; (sec_type, end_date) serves
-- universe-wide "relief peaks printed on date X" queries.
CREATE INDEX IF NOT EXISTS idx_rise_fall_reliefs_sec_end
    ON analysis_composites.rise_fall_reliefs (sec_type, end_date);

COMMENT ON TABLE  analysis_composites.rise_fall_reliefs IS 'Rise/Fall Asymmetry composite — relief moves inside legs: one row per >=2% move against its leg, closed by a later new leg extreme (fall leg: relief rally low->peak; rise leg: pullback high->trough), with the move size, duration, and whether its origin sits in the parent leg''s first half (the rebound-timing gauge). The trailing unclosed relief belongs to the NEXT leg. Written by python -m analysis.analysis_composites --rf-only alongside rise_fall_legs.';
COMMENT ON COLUMN analysis_composites.rise_fall_reliefs.sec_type       IS 'Security type (static.label_dim ''sec_type'' code): 0=etf 1=index 2=stock.';
COMMENT ON COLUMN analysis_composites.rise_fall_reliefs.code           IS 'Security code.';
COMMENT ON COLUMN analysis_composites.rise_fall_reliefs.leg_start_date IS 'Parent leg''s start_date (rise_fall_legs PK member).';
COMMENT ON COLUMN analysis_composites.rise_fall_reliefs.start_date     IS 'The relief''s origin date — the leg-extreme it departs from (fall: the local low; rise: the local high). Part of the PK; two reliefs cannot share an origin.';
COMMENT ON COLUMN analysis_composites.rise_fall_reliefs.side           IS 'Parent leg''s direction (static.label_dim ''rf_leg_side'' code): 0=rise (this row is a pullback), 1=fall (this row is a rebound rally).';
COMMENT ON COLUMN analysis_composites.rise_fall_reliefs.end_date       IS 'The relief''s extreme date (fall: rebound peak; rise: pullback trough).';
COMMENT ON COLUMN analysis_composites.rise_fall_reliefs.size_pct       IS '|Relief move| %: fall peak/origin - 1; rise origin/trough - 1.';
COMMENT ON COLUMN analysis_composites.rise_fall_reliefs.days           IS 'Trading rows from the origin to the relief extreme.';
COMMENT ON COLUMN analysis_composites.rise_fall_reliefs.first_half     IS 'TRUE when the relief''s origin sits in the parent leg''s FIRST half (early relief; A-share falls'' reliefs measure ~60% first-half).';
