-- ----------------------------------------------------------------------------
-- Table: us_treasury
--   ← US Treasury daily par yield curve (wide: one column per published
--     tenor) + the market-standard term spreads (long − short sign)
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: US Treasury par yields across maturities per day — the US risk-free curve — with the market-standard term spreads (10Y−2Y, 10Y−3M).
-- tags: us treasury, 美债, yield curve, 收益率曲线, term spread, 期限利差, 2s10s, 3m10s, curve inversion, 曲线倒挂, rates, 利率, risk-free, 无风险利率

CREATE TABLE IF NOT EXISTS stats.us_treasury (
    date                      DATE          NOT NULL,
    us_1m                     NUMERIC(8,4),
    us_2m                     NUMERIC(8,4),
    us_3m                     NUMERIC(8,4),
    us_4m                     NUMERIC(8,4),
    us_6m                     NUMERIC(8,4),
    us_1y                     NUMERIC(8,4),
    us_2y                     NUMERIC(8,4),
    us_3y                     NUMERIC(8,4),
    us_5y                     NUMERIC(8,4),
    us_7y                     NUMERIC(8,4),
    us_10y                    NUMERIC(8,4),
    us_20y                    NUMERIC(8,4),
    us_30y                    NUMERIC(8,4),
    -- market-standard term spreads (期限利差), long − short so the
    -- sign reads the way practitioners quote them:
    --   2s10s = us_10y − us_2y, 3m10s = us_10y − us_3m
    term_spread_2s10s         NUMERIC(8,4),
    term_spread_3m10s         NUMERIC(8,4),

    CONSTRAINT pk_us_treasury PRIMARY KEY (date),
    CONSTRAINT fk_us_treasury_date FOREIGN KEY (date) REFERENCES stats.us_macro_identity(date)
);

COMMENT ON TABLE  stats.us_treasury                IS 'US Treasury daily par yield curve (all in %), wide: one us_<tenor> column per tenor the Treasury publishes (1m/2m/3m/4m/6m/1y/2y/3y/5y/7y/10y/20y/30y; 4m only from 2022-10 — NULL before), plus the market-standard term spreads in % points (x100 = bp). The 2s10s/3m10s spreads are THE recession-watch readings: negative = inversion (the 2022-2023 cycle), the debt_treasury counterpart uses a 1Y base while these use pair naming because the US watch points are long−short pairs.';
COMMENT ON COLUMN stats.us_treasury.us_10y         IS '10Y UST par yield (%) — the global risk-free benchmark.';
COMMENT ON COLUMN stats.us_treasury.us_2y          IS '2Y UST par yield (%) — the front end most levered to the Fed path.';
COMMENT ON COLUMN stats.us_treasury.us_30y         IS '30Y UST par yield (%) — the long-duration end.';
COMMENT ON COLUMN stats.us_treasury.term_spread_2s10s IS '2s10s term spread (期限利差): us_10y − us_2y, percentage points (x100 = bp). Positive = upward-sloping (normal); negative = inversion — the classic recession signal.';
COMMENT ON COLUMN stats.us_treasury.term_spread_3m10s IS '3m10s term spread (期限利差): us_10y − us_3m, percentage points (x100 = bp) — the Fed-watch variant of the curve-slope reading.';
