
-- ----------------------------------------------------------------------------
-- Table: debt_treasury
--   ← China treasury bond yield curve (wide: one column per standard tenor)
--     + the curve's term spreads over the 1Y base (wide, one column per
--     tenor above 1Y)
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: China treasury bond yields across maturities per day — the risk-free curve — with each tenor's term spread (yield above the 1Y base).
-- tags: debt, 债券, treasury, 国债, yield curve, 收益率曲线, term spread, 期限利差, curve slope, 利率曲线斜率, rates, 利率

CREATE TABLE IF NOT EXISTS stats.debt_treasury (
    date                      DATE          NOT NULL,
    cb_0d                     NUMERIC(8,4),
    cb_1m                     NUMERIC(8,4),
    cb_2m                     NUMERIC(8,4),
    cb_3m                     NUMERIC(8,4),
    cb_6m                     NUMERIC(8,4),
    cb_9m                     NUMERIC(8,4),
    cb_1y                     NUMERIC(8,4),
    cb_2y                     NUMERIC(8,4),
    cb_3y                     NUMERIC(8,4),
    cb_5y                     NUMERIC(8,4),
    cb_7y                     NUMERIC(8,4),
    cb_10y                    NUMERIC(8,4),
    cb_15y                    NUMERIC(8,4),
    cb_20y                    NUMERIC(8,4),
    cb_30y                    NUMERIC(8,4),
    cb_40y                    NUMERIC(8,4),
    cb_50y                    NUMERIC(8,4),
    -- composite tenor means (computed in builds.bond from standard tenors):
    --   cb_all   = arithmetic mean of all published standard tenors (0d..50y)
    --   cb_short = arithmetic mean of short standard tenors (<= 1y: 0d..1y)
    --   cb_long  = arithmetic mean of long standard tenors (> 1y: 2y..50y)
    cb_all                    NUMERIC(8,4),
    cb_short                  NUMERIC(8,4),
    cb_long                   NUMERIC(8,4),
    -- term spreads (期限利差): cb_<tenor> − cb_1y, one per tenor above 1Y
    -- plus term_spread_long (cb_long − cb_1y)
    term_spread_2y            NUMERIC(8,4),
    term_spread_3y            NUMERIC(8,4),
    term_spread_5y            NUMERIC(8,4),
    term_spread_7y            NUMERIC(8,4),
    term_spread_10y           NUMERIC(8,4),
    term_spread_15y           NUMERIC(8,4),
    term_spread_20y           NUMERIC(8,4),
    term_spread_30y           NUMERIC(8,4),
    term_spread_40y           NUMERIC(8,4),
    term_spread_50y           NUMERIC(8,4),
    term_spread_long          NUMERIC(8,4),

    CONSTRAINT pk_debt_treasury PRIMARY KEY (date),
    CONSTRAINT fk_debt_treasury_date FOREIGN KEY (date) REFERENCES stats.debt_calendar(date)
);

COMMENT ON TABLE  stats.debt_treasury                  IS 'China treasury bond yield curve (all in %), wide: one cb_<tenor> column per ChinaBond standard tenor (0d … 50y) plus three composite mean columns (cb_all = mean of all standard tenors, cb_short = mean of <= 1Y tenors 0d..1y, cb_long = mean of > 1Y tenors 2y..50y), and one term_spread_<tenor> column per tenor above 1Y plus term_spread_long (cb_long − cb_1y) — the curve''s slope / term premium (% points, x100 = bp). The term-spread block is the treasury counterpart of stats.debt_credit_curve.spread_pct: that one prices CREDIT risk (curve yield − same-tenor treasury), this one prices MATURITY (tenor yield − 1Y).';
COMMENT ON COLUMN stats.debt_treasury.cb_30y           IS '30Y CGB yield (%) — proxy for long-duration risk-free rate.';
COMMENT ON COLUMN stats.debt_treasury.cb_all           IS 'Arithmetic mean (%) of all published standard CGB tenors (cb_0d … cb_50y) on date.';
COMMENT ON COLUMN stats.debt_treasury.cb_short         IS 'Arithmetic mean (%) of short CGB tenors (<= 1Y: cb_0d … cb_1y) on date.';
COMMENT ON COLUMN stats.debt_treasury.cb_long          IS 'Arithmetic mean (%) of long CGB tenors (> 1Y: cb_2y … cb_50y) on date.';
COMMENT ON COLUMN stats.debt_treasury.term_spread_10y  IS 'Term spread (期限利差): cb_10y − cb_1y, percentage points (x100 = bp) — the benchmark curve-slope reading; positive = upward-sloping (normal), narrowing = flattening, negative = inversion.';
COMMENT ON COLUMN stats.debt_treasury.term_spread_5y   IS 'Term spread (期限利差): cb_5y − cb_1y, percentage points (x100 = bp) — the belly of the curve against the 1Y base.';
COMMENT ON COLUMN stats.debt_treasury.term_spread_30y  IS 'Term spread (期限利差): cb_30y − cb_1y, percentage points (x100 = bp) — the long end against the 1Y base (duration sentiment).';
COMMENT ON COLUMN stats.debt_treasury.term_spread_long IS 'Term spread (期限利差): cb_long − cb_1y, percentage points (x100 = bp) — mean > 1Y CGB curve minus the 1Y base.';
