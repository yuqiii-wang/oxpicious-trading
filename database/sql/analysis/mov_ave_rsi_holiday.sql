-- ============================================================================
--  Table: analysis.mov_ave_rsi_holiday  (per-asset+date non-trading-day risk)
--    One row per (sec_type, code, date). For each trading day D, captures
--    information about the PREVIOUS calendar day (D-1) and today's price
--    gaps that are relevant for assessing gap risk after non-trading periods.
--
--  Columns:
--    sec_type, code, date              — PK; identifies the asset universe
--                                      (etf vs index vs stock), ticker, and
--                                      the current trading day.
--    is_prev_day_trading              — TRUE if D-1 was a trading day
--                                      (is_trading_day(D-1) == True).
--    is_prev_day_weekend              — TRUE if D-1 was a weekend
--                                      (Saturday or Sunday) that was NOT
--                                      an adjusted workday.
--    is_prev_day_holiday              — TRUE if D-1 was an official
--                                      Chinese public holiday (CN_HOLIDAYS).
--    is_prev_day_long_holiday         — TRUE if D-1 was part of a long
--                                      holiday period (>= 3 consecutive
--                                      non-trading days including at least
--                                      one official holiday — distinguishes
--                                      Spring Festival / Golden Week from
--                                      single-day holidays + adjacent
--                                      weekends).
--    non_trading_day_count            — Number of consecutive non-trading
--                                      calendar days ending on D-1
--                                      (inclusive). 0 if D-1 was a trading
--                                      day.
--    today_high_low_gap               — (high - low) / close on date D.
--                                      Intraday volatility measure.
--                                      NUMERIC(18,4) as a ratio
--                                      (e.g. 0.0150 = 1.50%). NOT NULL
--                                      DEFAULT 0.0 when OHLC is missing.
--    today_open_close_gap             — (close - open) / open on date D.
--                                      Intraday direction/impulse.
--                                      NUMERIC(18,4) as a ratio. NOT NULL
--                                      DEFAULT 0.0 when OHLC is missing.
--
--  FK: (sec_type, code, date) → analysis.mov_ave_rsi(sec_type, code, date)
--      ON DELETE CASCADE. Rows only exist for dates already in mov_ave_rsi
--      — data integrity is guaranteed by the parent pipeline's INNER JOIN
--      on source tables. The CASCADE lets the identity→rsi FK cascade
--      (mov_ave_spreads/04_mov_ave_rsi.sql) flow through: deleting an
--      identity row removes its rsi row AND its holiday row instead of
--      erroring.
--
--  Populated by the internal holiday step of `analysis.mov_ave_spread`
--  (see holiday.py). Incremental upsert by missing dates; --force truncates
--  first.
--
--  NOTE: The table is rebuilt from scratch on every full run. Incremental
--  mode only adds missing dates. Holiday/weekend classification uses the
--  project calendar in `_common._holidays_and_weekdays` (CN_HOLIDAYS +
--  CN_ADJUSTED_WORKDAYS, 2020-2026).
-- ============================================================================

-- Drop prior version for clean reinstall. CASCADE handles dependent objects
-- (views, triggers) if any exist; the registry row re-registers via the
-- runtime upsert_analysis_identity.
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: How each security trades around non-trading days — the pre-holiday context and the holiday-adjacent intraday gaps.
-- tags: holiday, 假期, rsi, gap, 跳空, non-trading day, 非交易日

DROP TABLE IF EXISTS analysis.mov_ave_rsi_holiday CASCADE;

CREATE TABLE analysis.mov_ave_rsi_holiday (
    sec_type        SMALLINT     NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry
    code            TEXT         NOT NULL,
    date            DATE         NOT NULL,

    is_prev_day_trading    BOOLEAN      NOT NULL DEFAULT FALSE,
    is_prev_day_weekend    BOOLEAN      NOT NULL DEFAULT FALSE,
    is_prev_day_holiday    BOOLEAN      NOT NULL DEFAULT FALSE,
    is_prev_day_long_holiday BOOLEAN    NOT NULL DEFAULT FALSE,
    non_trading_day_count  INTEGER      NOT NULL DEFAULT 0,
    today_high_low_gap     NUMERIC(18,4) NOT NULL DEFAULT 0.0,
    today_open_close_gap   NUMERIC(18,4) NOT NULL DEFAULT 0.0,

    CONSTRAINT pk_mov_ave_rsi_holiday PRIMARY KEY (code, sec_type, date),
    CONSTRAINT fk_non_trading_day_risk_expiry
        FOREIGN KEY (code, sec_type, date)
        REFERENCES analysis.mov_ave_rsi (code, sec_type, date)
        ON DELETE CASCADE,
    CONSTRAINT chk_mov_ave_rsi_holiday_sec_type
        CHECK (sec_type IN (0, 1, 2, 3, 5))  -- label codes: 0=etf 1=index 2=stock 3=industry 5=macro (the mov_ave family's scopes; 4=debt is the oracle tier's curve domain, no rows here)
) PARTITION BY HASH (code);

-- Native hash partitions (16) keyed by code — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p15
SELECT public.create_hash_partitions('analysis', 'mov_ave_rsi_holiday', 16);


-- sec_type/date access path (2026-12-08, monitor.sql_audit): the shared
-- date-axis probes (DISTINCT date / MAX(date) —
-- _common/pre_check_and_load/missing_dates.py, the step target
-- resolvers) filter sec_type (+ candidate dates), which the code-led PK
-- cannot serve; each probe was a full scan of this table. The probe is
-- candidate-bounded (see missing_dates.py), so this index turns it into
-- a handful of seeks.
CREATE INDEX IF NOT EXISTS idx_mov_ave_rsi_holiday_sec_type_date
    ON analysis.mov_ave_rsi_holiday (sec_type, date);

-- NOTE: no separate (sec_type, code, date) index — the PK already covers
-- that lookup (same rationale as mov_ave_spreads_detail / mov_ave_rsi).

COMMENT ON TABLE  analysis.mov_ave_rsi_holiday IS
    'Non-trading-day risk analysis: one row per (code, sec_type, date). '
    'For each trading day D, captures whether the previous calendar day '
    '(D-1) was a trading day / weekend / holiday / long holiday, the '
    'consecutive non-trading-day count ending on D-1, and today''s '
    'intraday high-low gap and open-close gap. Populated by the internal '
    'holiday step of analysis.mov_ave_spread (holiday.py).';
COMMENT ON COLUMN analysis.mov_ave_rsi_holiday.sec_type IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf (ETF), 1 = index (CSI-style index), 2 = stock (individual equity), 3 = industry (composite industry, code = stats.sec_classification.industry_id).';
COMMENT ON COLUMN analysis.mov_ave_rsi_holiday.code IS
    'Ticker. ETFs bare 6-digit (e.g. "510050"); indices bare code (e.g. "000300"); stocks keep their exchange suffix (e.g. "600008.SS"); industry (sec_type=3): industry_id (e.g. "BANKS").';
COMMENT ON COLUMN analysis.mov_ave_rsi_holiday.date IS
    'Business date (trading day) — the current day D. Previous-day flags refer to D-1 (calendar day).';
COMMENT ON COLUMN analysis.mov_ave_rsi_holiday.is_prev_day_trading IS
    'TRUE if the previous calendar day (D-1) was a trading day per the project calendar (CN_HOLIDAYS + CN_ADJUSTED_WORKDAYS).';
COMMENT ON COLUMN analysis.mov_ave_rsi_holiday.is_prev_day_weekend IS
    'TRUE if D-1 was a weekend (Sat/Sun) that was NOT an adjusted workday.';
COMMENT ON COLUMN analysis.mov_ave_rsi_holiday.is_prev_day_holiday IS
    'TRUE if D-1 was an official Chinese public holiday (in CN_HOLIDAYS).';
COMMENT ON COLUMN analysis.mov_ave_rsi_holiday.is_prev_day_long_holiday IS
    'TRUE if D-1 was part of a long holiday period (>= 3 consecutive non-trading days including at least one official holiday). Distinguishes Spring Festival / Golden Week from single-day holidays with adjacent weekends.';
COMMENT ON COLUMN analysis.mov_ave_rsi_holiday.non_trading_day_count IS
    'Number of consecutive non-trading calendar days ending on D-1 (inclusive). 0 when D-1 was a trading day.';
COMMENT ON COLUMN analysis.mov_ave_rsi_holiday.today_high_low_gap IS
    '(high - low) / close on date D. Intraday volatility ratio (e.g. 0.0150 = 1.50%). NUMERIC(18,4). DEFAULT 0.0 when OHLC is missing.';
COMMENT ON COLUMN analysis.mov_ave_rsi_holiday.today_open_close_gap IS
    '(close - open) / open on date D. Intraday direction/impulse ratio. NUMERIC(18,4). DEFAULT 0.0 when OHLC is missing.';