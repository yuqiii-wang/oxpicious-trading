
-- ----------------------------------------------------------------------------
-- Table: us_index
--   ← Daily OHLC + change + volume for the headline US indices — the
--     equity trio plus the computed US Dollar Index (long (code, date)
--     grain — mirrors macro_basic_stats' shape; the date-grain treasury
--     face is stats.us_treasury / v_us_treasury_daily)
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Daily OHLC bars for the headline US indices — S&P 500, NASDAQ Composite, Dow Jones and the US Dollar Index (reconstructed from the basket pairs with the ICE formula) — with day-over-day change and volume.
-- tags: us equity, 美股, sp500, 标普500, nasdaq, 纳斯达克, dow jones, 道琼斯, dollar index, 美元指数, dxy, us dollar, ohlcv, K线, index, 股指

CREATE TABLE IF NOT EXISTS stats.us_index (
    date                      DATE          NOT NULL,
    code                      TEXT          NOT NULL,
    open                      NUMERIC(18,4),
    high                      NUMERIC(18,4),
    low                       NUMERIC(18,4),
    close                     NUMERIC(18,4),
    change                    NUMERIC(18,4),
    change_pct                NUMERIC(10,4),
    volume                    NUMERIC(24,4),

    CONSTRAINT pk_us_index PRIMARY KEY (code, date),
    CONSTRAINT fk_us_index_date FOREIGN KEY (date) REFERENCES stats.us_macro_identity(date),
    CONSTRAINT chk_us_index_code_format CHECK (code ~ '^[A-Z][A-Z0-9]{1,11}$')
);

COMMENT ON TABLE  stats.us_index               IS 'US headline index daily OHLC + change + volume, one row per (code, date) for the closed four-code set: "SPX" (S&P 500), "IXIC" (NASDAQ Composite — the composite, NOT the NDX 100), "DJI" (Dow Jones Industrial Average), "DXY" (US Dollar Index — reconstructed from the six basket pairs'' daily closes with the ICE USDX formula; validated vs the ICE quote to ±0.02). Source CSVs under temps/us_index/ parsed by builds/us_macro: the equity trio from sina US_MinKService.getDailyK (downloads.macro.us_index; replaces eastmoney push2his blocked 2026-12-01), DXY from downloads.macro.usd_index (six sina forex pair klines; replaces the direct 100.UDI quote fetch after push2his went unreachable from this host 2026-12-02).';
COMMENT ON COLUMN stats.us_index.code          IS 'Index code, uppercase symbol: "SPX" (S&P 500), "IXIC" (NASDAQ Composite), "DJI" (Dow Jones Industrial Average), "DXY" (US Dollar Index, ICE-formula reconstruction). Display labels live with the UI series consts.';
COMMENT ON COLUMN stats.us_index.open          IS 'Opening value (开盘).';
COMMENT ON COLUMN stats.us_index.high          IS 'Highest value (最高).';
COMMENT ON COLUMN stats.us_index.low           IS 'Lowest value (最低).';
COMMENT ON COLUMN stats.us_index.close         IS 'Closing value (收盘). For DXY this is the exact ICE-formula reconstruction from the six pairs'' simultaneous daily closes (high/low use the pairs'' per-day extremes — mild bounds, see downloads.macro.usd_index).';
COMMENT ON COLUMN stats.us_index.change        IS 'Change vs the index''s previous trading-day close (涨跌 = 今收盘 − 前收盘), computed in builds/us_macro.';
COMMENT ON COLUMN stats.us_index.change_pct    IS 'Percentage change vs the previous close in % (涨跌幅), computed in builds/us_macro.';
COMMENT ON COLUMN stats.us_index.volume        IS 'Traded volume where the source publishes it (成交量; index-constituent share volume, exchange-reported) — NULL when absent. The dollar index (DXY) is a computed reconstruction: no volume exists, stored as 0.';

-- ----------------------------------------------------------------------------
-- Indexes for us_index
--   (code, date) PK covers code-first lookups — keep a date-first index.
-- ----------------------------------------------------------------------------

CREATE INDEX IF NOT EXISTS idx_us_index_date
    ON stats.us_index (date);
