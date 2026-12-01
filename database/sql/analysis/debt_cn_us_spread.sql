-- ============================================================================
--  Debt CN-US Spread (中美利差) — one row per trading day where BOTH the
--  ChinaBond and the US Treasury curves are published: the matched CGB
--  and UST yields at four tenors and the CGB−UST spreads.
--
--    Table: analysis.debt_cn_us_spread
--    PK: (date) — unpartitioned (~200 rows/year; market_participation
--    precedent for small unpartitioned analysis tables)
--
--  POPULATION
--    analysis.debt_analytics (Python module). ALL INSERTs in Python.
--    Incremental by missing dates; --force truncates and regenerates.
--
--  SOURCES (read via database/sql_views/analysis/debt_analytics/fetch/
--  templates):
--      cgb — stats.debt_treasury (cb_2y / cb_5y / cb_10y / cb_30y).
--      ust — stats.us_treasury (us_2y / us_5y / us_10y / us_30y), the US
--            Treasury daily par yields (stats.us_macro_identity calendar —
--            US banking days, NOT stats.debt_calendar).
--
--  METRIC DEFINITIONS (all in %, spreads in percentage points, x100 = bp)
--    cb_<T> / us_<T> = the two curves' yields at the tenor, as published.
--    spread_<T>      = cb_<T> − us_<T>. NEGATIVE = the CGB yields less than
--                      the UST (the standing state since 2022 — the
--                      inverted 中美利差); its swing is the foreign-flow
--                      and CNY-pressure gauge. Rows exist only on dates
--                      where all eight yields are published (inner join:
--                      ~1607 of the 1722 CGB dates — US holidays drop out).
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The China-US treasury yield spread (中美利差) per trading day — the matched CGB and US Treasury yields at 2Y / 5Y / 10Y / 30Y and the CGB−UST spreads.
-- tags: debt, 债券, cn us spread, 中美利差, us china spread, rate differential, 利差, cgb, 国债, us treasury, 美债, ust, 10y spread, 十年利差, foreign flows, 外资, cny pressure, 汇率压力, rates, 利率, yield curve, 收益率曲线


CREATE TABLE IF NOT EXISTS analysis.debt_cn_us_spread (
    date                DATE          NOT NULL,

    cb_2y               NUMERIC(8,4)  NOT NULL,  -- CGB 2Y yield (stats.debt_treasury), %
    cb_5y               NUMERIC(8,4)  NOT NULL,  -- CGB 5Y yield, %
    cb_10y              NUMERIC(8,4)  NOT NULL,  -- CGB 10Y yield, %
    cb_30y              NUMERIC(8,4)  NOT NULL,  -- CGB 30Y yield, %
    us_2y               NUMERIC(8,4)  NOT NULL,  -- US Treasury 2Y par yield (stats.us_treasury), %
    us_5y               NUMERIC(8,4)  NOT NULL,  -- US Treasury 5Y yield, %
    us_10y              NUMERIC(8,4)  NOT NULL,  -- US Treasury 10Y yield, %
    us_30y              NUMERIC(8,4)  NOT NULL,  -- US Treasury 30Y yield, %

    spread_2y           NUMERIC(10,6) NOT NULL,  -- cb_2y − us_2y, percentage points
    spread_5y           NUMERIC(10,6) NOT NULL,  -- cb_5y − us_5y
    spread_10y          NUMERIC(10,6) NOT NULL,  -- cb_10y − us_10y — THE 中美利差 headline
    spread_30y          NUMERIC(10,6) NOT NULL,  -- cb_30y − us_30y

    CONSTRAINT pk_debt_cn_us_spread PRIMARY KEY (date)
);

CREATE INDEX IF NOT EXISTS idx_debt_cn_us_spread_date
    ON analysis.debt_cn_us_spread (date);

COMMENT ON TABLE  analysis.debt_cn_us_spread IS 'The China-US treasury yield spread (中美利差) per trading day: the matched CGB (stats.debt_treasury) and US Treasury (stats.us_treasury) yields at 2Y / 5Y / 10Y / 30Y and the CGB−UST spreads in percentage points (x100 = bp). The US side rides the US banking-day calendar (stats.us_macro_identity), so rows exist only where BOTH curves are published (~1607 of the 1722 CGB dates). Built by analysis.debt_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.date       IS 'Trading date where both curves are published (the inner join of stats.debt_treasury and stats.us_treasury dates).';
COMMENT ON COLUMN analysis.debt_cn_us_spread.cb_2y      IS 'CGB 2Y yield (stats.debt_treasury.cb_2y), %.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.cb_5y      IS 'CGB 5Y yield (stats.debt_treasury.cb_5y), %.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.cb_10y     IS 'CGB 10Y yield (stats.debt_treasury.cb_10y), %.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.cb_30y     IS 'CGB 30Y yield (stats.debt_treasury.cb_30y), %.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.us_2y      IS 'US Treasury 2Y par yield (stats.us_treasury.us_2y), %.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.us_5y      IS 'US Treasury 5Y par yield (stats.us_treasury.us_5y), %.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.us_10y     IS 'US Treasury 10Y par yield (stats.us_treasury.us_10y), %.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.us_30y     IS 'US Treasury 30Y par yield (stats.us_treasury.us_30y), %.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.spread_2y  IS 'CGB 2Y − UST 2Y, percentage points (x100 = bp). The policy-differential proxy tenor.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.spread_5y  IS 'CGB 5Y − UST 5Y, percentage points.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.spread_10y IS 'CGB 10Y − UST 10Y, percentage points — THE 中美利差 headline tenor. Negative = the CGB yields less than the UST (the standing state since 2022); a narrowing swing is the foreign-inflow / CNY-pressure relief reading.';
COMMENT ON COLUMN analysis.debt_cn_us_spread.spread_30y IS 'CGB 30Y − UST 30Y, percentage points — the long-end duration-premium gap.';
