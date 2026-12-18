-- ============================================================================
--  Table: analysis.mov_ave_high_low
--
--  Per-(code, date) ROLLING N-DAY HIGH / LOW of the mov_ave_spread
--  analysis (the high_low internal step, steps/high_low.py): for each
--  window W ∈ {20, 60, 120, 252} trading days, the window's high, its
--  low, where the close sits inside that range, and how fresh the two
--  extremes are — computed from the SAME source frame the parent
--  pipeline already loaded, one row per source row.
--
--  WHY ITS OWN TABLE — the donchian METHOD of
--  analysis.mov_ave_spreads_roof_floor_estimates already stores the
--  window extremes, but only for the roof/floor windows {60, 120, 252,
--  504, 756, 1260}: the 20d window is deliberately NOT a roof/floor
--  window (config.roof_floor_estimate), and the lines table's
--  high/low_over_period are half-window trendline ANCHORS, not the
--  window extremes. The N-day high / low is its own concept: one
--  WIDE row per (sec_type, code, date) — the detail table's grain —
--  carrying all four windows.
--
--  THE WINDOW — the strictly-causal [date − W + 1, date] in the code's
--  trading-day rows, the row's own bar included; the high is the
--  window's MAXIMUM intraday high, the low its MINIMUM intraday low
--  (the same bar basis as the donchian estimate: ETFs read the adjusted
--  OHLC, index / stock the published OHLC, industry the composite's
--  mean high / mean low).
--
--  FULL WINDOWS ONLY (differs from the roof/floor family, whose windows
--  are partial at a code's history start): a value exists only once the
--  window holds W valid bars — high_20d first appears on a code's 20th
--  bar, high_252d on its 252nd; the earlier rows of the table are NULL.
--  A "252-day high" over 30 bars would be a 30-day high: the NULL says
--  so instead of pretending. The rows still exist from the code's first
--  bar (the family's one-row-per-source-row grain). A bar is NOT valid
--  when a side of its range is NULL, nor when it is BROKEN — a
--  zero-stub bar (high = low = 0 beside a close: the stock / ETF basic
--  stats emit them around listings and suspensions) or an inverted bar
--  (high below low: every DXY row of stats.us_index) — so a window that
--  holds one is NULL rather than carrying a 0 or a swapped extreme.
--
--  WHAT THE COLUMNS READ
--    high_Wd / low_Wd        the W-day high / low.
--    range_pos_Wd            (close − low_Wd) / (high_Wd − low_Wd): the
--                            close's position inside the W-day range — 0
--                            at the low, 1 at the high; NULL when the
--                            window is flat.
--    days_since_high_Wd      trading days back to the LATEST bar whose
--                            high equals high_Wd: 0 = this row's own bar
--                            IS the W-day high (a new W-day high); k =
--                            the high is k trading days old. Ties go to
--                            the latest bar.
--    days_since_low_Wd       the same on the low side.
--
--  Populated by the internal high_low step of `analysis.mov_ave_spread`
--  (nightly, incremental; the first history fill is the manual
--  `--steps mov_ave_high_low --backfill` run).
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each security-day's rolling 20 / 60 / 120 / 252-day highs and lows — how far the close sits inside each range and how many trading days old the extreme is (new N-day high / low).
-- tags: n-day high, N日新高, new high, 新高, 52-week high, 52周新高, 年内新高, n-day low, N日新低, new low, 新低, high, 最高价, low, 最低价, range position, 区间位置, days since high, 距新高天数, breakout, 突破, breakdown, 跌破, donchian, 唐奇安, channel, 通道, 20d, 60d, 120d, 252d, indicators, 技术指标, price extremes, 价格极值

DROP TABLE IF EXISTS analysis.mov_ave_high_low CASCADE;

CREATE TABLE analysis.mov_ave_high_low (
    sec_type               SMALLINT     NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry 5=macro
    code                   TEXT         NOT NULL,
    date                   DATE         NOT NULL,

    high_20d               NUMERIC(30,6),
    low_20d                NUMERIC(30,6),
    range_pos_20d          NUMERIC(8,6),
    days_since_high_20d    INTEGER,
    days_since_low_20d     INTEGER,

    high_60d               NUMERIC(30,6),
    low_60d                NUMERIC(30,6),
    range_pos_60d          NUMERIC(8,6),
    days_since_high_60d    INTEGER,
    days_since_low_60d     INTEGER,

    high_120d              NUMERIC(30,6),
    low_120d               NUMERIC(30,6),
    range_pos_120d         NUMERIC(8,6),
    days_since_high_120d   INTEGER,
    days_since_low_120d    INTEGER,

    high_252d              NUMERIC(30,6),
    low_252d               NUMERIC(30,6),
    range_pos_252d         NUMERIC(8,6),
    days_since_high_252d   INTEGER,
    days_since_low_252d    INTEGER,

    CONSTRAINT pk_mov_ave_high_low PRIMARY KEY (code, sec_type, date)
) PARTITION BY HASH (code);

-- Native hash partitions (16) keyed on code — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p15
SELECT public.create_hash_partitions('analysis', 'mov_ave_high_low', 16);

-- sec_type/date access path (the 2026-12-08 monitor.sql_audit convention):
-- the shared date-axis probes (DISTINCT date / MAX(date) —
-- _common/pre_check_and_load/missing_dates.py, the step target resolvers,
-- the freshness checks) filter sec_type (+ candidate dates), which the
-- code-led PK cannot serve. The probe is candidate-bounded, so this
-- index turns it into a handful of seeks.
CREATE INDEX IF NOT EXISTS idx_mov_ave_high_low_sec_type_date
    ON analysis.mov_ave_high_low (sec_type, date);

-- The PK (code, sec_type, date) serves per-code lookups; this index
-- serves the sec_type-leading reads (a universe fetch, the daily check,
-- a scoped purge) — the mov_ave_rsi / mov_ave_money_flow precedent.
CREATE INDEX IF NOT EXISTS idx_mov_ave_high_low_sec_type_code_date
    ON analysis.mov_ave_high_low (sec_type, code, date);

-- ----------------------------------------------------------------------------
--  Comments
-- ----------------------------------------------------------------------------
COMMENT ON TABLE  analysis.mov_ave_high_low IS 'Rolling N-day highs / lows (WIDE format, one row per (code, sec_type, date) — ETF + Index + Stock + Industry + Macro): for each window W ∈ {20, 60, 120, 252} trading days, the window''s maximum intraday high (high_Wd), minimum intraday low (low_Wd), the close''s position inside that range (range_pos_Wd) and the trading days back to the latest bar that set each extreme (days_since_high_Wd / days_since_low_Wd; 0 = a new W-day high / low on this row). The window is the strictly-causal [date − W + 1, date] in the code''s trading-day rows, the row''s own bar included, and a value exists ONLY once the window is full of valid bars (high_20d from a code''s 20th bar, high_252d from its 252nd; earlier rows NULL — no partial windows, unlike the roof/floor family). A bar with a NULL, zero-stub (high = low = 0) or inverted (high < low) extreme is not a valid bar, so a window holding one is NULL. The donchian rows of analysis.mov_ave_spreads_roof_floor_estimates repeat the 60/120/252 extremes inside a six-method LONG table that has no 20d window; this table is the N-day high / low on its own. Populated by analysis.mov_ave_spread (internal high_low step).';
COMMENT ON COLUMN analysis.mov_ave_high_low.sec_type IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf (ETF), 1 = index (CSI-style index), 2 = stock (individual equity), 3 = industry (composite industry), 5 = macro (macro series).';
COMMENT ON COLUMN analysis.mov_ave_high_low.code IS 'Ticker. ETFs bare 6-digit (e.g. "510050"); indices bare code (e.g. "000300"); stocks keep their exchange suffix (e.g. "600008.SS"); industries their industry_id.';
COMMENT ON COLUMN analysis.mov_ave_high_low.date IS 'Business date (trading day) the window ends AT — strictly causal (no lookahead past this date).';
COMMENT ON COLUMN analysis.mov_ave_high_low.high_20d IS 'The 20-day high: maximum intraday high over the last 20 trading-day rows ending at this row (inclusive). NULL until the code has 20 valid bars.';
COMMENT ON COLUMN analysis.mov_ave_high_low.low_20d IS 'The 20-day low: minimum intraday low over the last 20 trading-day rows ending at this row (inclusive). NULL until the code has 20 valid bars.';
COMMENT ON COLUMN analysis.mov_ave_high_low.range_pos_20d IS '(close − low_20d) / (high_20d − low_20d): the close''s position inside the 20-day range — 0 at the low, 1 at the high. NULL until the window is full or when the window is flat (high = low).';
COMMENT ON COLUMN analysis.mov_ave_high_low.days_since_high_20d IS 'Trading days back to the LATEST bar whose high equals high_20d: 0 = this row''s own bar IS the 20-day high (a new 20-day high); k = the high is k trading days old. Ties go to the latest bar. NULL until the window is full.';
COMMENT ON COLUMN analysis.mov_ave_high_low.days_since_low_20d IS 'Trading days back to the LATEST bar whose low equals low_20d: 0 = this row''s own bar IS the 20-day low (a new 20-day low); k = the low is k trading days old. Ties go to the latest bar. NULL until the window is full.';
COMMENT ON COLUMN analysis.mov_ave_high_low.high_60d IS 'The 60-day high — same construction as high_20d. NULL until the code has 60 valid bars.';
COMMENT ON COLUMN analysis.mov_ave_high_low.low_60d IS 'The 60-day low — same construction as low_20d. NULL until the code has 60 valid bars.';
COMMENT ON COLUMN analysis.mov_ave_high_low.range_pos_60d IS 'The close''s position inside the 60-day range — same construction as range_pos_20d.';
COMMENT ON COLUMN analysis.mov_ave_high_low.days_since_high_60d IS 'Trading days back to the latest bar that set the 60-day high (0 = a new 60-day high on this row) — same construction as days_since_high_20d.';
COMMENT ON COLUMN analysis.mov_ave_high_low.days_since_low_60d IS 'Trading days back to the latest bar that set the 60-day low (0 = a new 60-day low on this row) — same construction as days_since_low_20d.';
COMMENT ON COLUMN analysis.mov_ave_high_low.high_120d IS 'The 120-day (semiannual) high — same construction as high_20d. NULL until the code has 120 valid bars.';
COMMENT ON COLUMN analysis.mov_ave_high_low.low_120d IS 'The 120-day (semiannual) low — same construction as low_20d. NULL until the code has 120 valid bars.';
COMMENT ON COLUMN analysis.mov_ave_high_low.range_pos_120d IS 'The close''s position inside the 120-day range — same construction as range_pos_20d.';
COMMENT ON COLUMN analysis.mov_ave_high_low.days_since_high_120d IS 'Trading days back to the latest bar that set the 120-day high (0 = a new 120-day high on this row) — same construction as days_since_high_20d.';
COMMENT ON COLUMN analysis.mov_ave_high_low.days_since_low_120d IS 'Trading days back to the latest bar that set the 120-day low (0 = a new 120-day low on this row) — same construction as days_since_low_20d.';
COMMENT ON COLUMN analysis.mov_ave_high_low.high_252d IS 'The 252-day (one trading year) high — same construction as high_20d. NULL until the code has 252 valid bars.';
COMMENT ON COLUMN analysis.mov_ave_high_low.low_252d IS 'The 252-day (one trading year) low — same construction as low_20d. NULL until the code has 252 valid bars.';
COMMENT ON COLUMN analysis.mov_ave_high_low.range_pos_252d IS 'The close''s position inside the 252-day range — same construction as range_pos_20d.';
COMMENT ON COLUMN analysis.mov_ave_high_low.days_since_high_252d IS 'Trading days back to the latest bar that set the 252-day high (0 = a new 252-day / one-year high on this row) — same construction as days_since_high_20d.';
COMMENT ON COLUMN analysis.mov_ave_high_low.days_since_low_252d IS 'Trading days back to the latest bar that set the 252-day low (0 = a new 252-day / one-year low on this row) — same construction as days_since_low_20d.';
