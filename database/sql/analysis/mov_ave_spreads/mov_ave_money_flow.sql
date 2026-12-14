-- ============================================================================
--  Table: analysis.mov_ave_money_flow
--
--  Per-(code, date) MONEY-FLOW indicators of the mov_ave_spread
--  analysis (the money_flow internal step, steps/money_flow.py): the
--  four volume-weighted indicators behind the Short-Term Movs signals
--  page's money-flow families (vwap / mfi / cmf / ad), computed from
--  the SAME source frame the parent pipeline already loaded — the
--  close, the published high / low and the house volume =
--  trading_amount (成交额, yuan) — one row per source row.
--
--  THE INPUT MODE (input_mode) — which of the OHLCV inputs the row's
--  SOURCE carries, stamped once at write time so every consumer (the
--  signals families' universe, the Short-Term Movs pick strip) filters
--  on the plain column:
--    0 ohlcv         high / low published + turnover > 0
--    1 close_volume  high / low missing or synthesized (is_ohl_estimated
--                    — high = low = close) + turnover > 0
--    2 ohlc_only     high / low published, no turnover
--    3 close_only    the close alone
--  WHAT EACH INDICATOR NEEDS:
--    VWAP, MFI   turnover                    — close + turnover is enough
--    CMF, A/D    turnover + published high/low — NOT computable on modes
--                1-3 (their whole content is the close's position inside
--                the day's range; no close-only substitute is published
--                under these names)
--
--  SHARED BUILDING BLOCKS (per row)
--    TP   typical price = (high + low + close) / 3 where the range is
--         published; = close otherwise (on a synthesized bar high = low =
--         close, so this is the formula's OWN value there — not a
--         substitute).
--    V    trading_amount; NULL or <= 0 reads as no turnover.
--
--  VWAP — the volume-weighted average price on DAILY bars (the
--  session VWAP resets every day and degenerates on one bar), as the
--  rolling and the month-anchored windows practitioners use:
--         w        = V / TP        (a SHARE-EQUIVALENT weight: turnover
--                                  deflated by the price level)
--         VWAP(N)  = sum(w * TP) / sum(w)  over the last N rows,
--                    inclusive of the day
--         vwap_month = the same sums since the calendar month's first row
--    With the day's shares standing in as V / TP (TP ~ the day's traded
--    average) this reproduces the textbook sum(TP * shares) / sum(shares)
--    to within ~0.005% (SSE Composite 000001, 1,663 windows) and works
--    for indices, ETFs, stocks and industry composites alike. It is NOT
--    sum(TP * V) / sum(V) — that counts the price level twice (a
--    +0.03..+0.09% upward bias vs the textbook form on 000001, up to
--    +1.1% in the worst 20-row window) — and NOT sum(V) / sum(shares):
--    an index has no share count of its own (turnover / shares is the
--    constituents' average share price, ~17 against a level of ~3,600).
--         vwap_20_sd  = sqrt(sum(w * TP^2) / sum(w) - VWAP(20)^2) — the
--                      volume-weighted sigma of the typical price around
--                      the rolling VWAP (the bands' width)
--         vwap_20_dev = (close - vwap_20) / vwap_20_sd — the close's
--                      extension in sigma
--
--  MFI(N) — the Money Flow Index, the volume-weighted RSI (Quong &
--  Soudack 1989): the day's raw money flow is its TURNOVER — positive
--  when TP rose, negative when it fell, NEITHER on a tie (the
--  majority convention); P = sum of positive, Ng = sum of negative over
--  the last N rows (simple sums, no Wilder smoothing);
--         MFI = 100 * P / (P + Ng)   (= 100 - 100 / (1 + P / Ng))
--  100 when Ng = 0, 0 when P = 0. The textbook TP * shares is only a
--  proxy for the money traded — turnover IS the money traded — so the
--  flow is the signed turnover itself (never TP * turnover, the same
--  price-level double count).
--
--  Money-flow multiplier / volume (Marc Chaikin) — the A/D and CMF base:
--         MFM    = ((close - low) - (high - close)) / (high - low)
--                = (2*close - high - low) / (high - low)   in [-1, +1]
--         ad_mfv = MFM * V — the day's MONEY FLOW VOLUME, the
--                  Accumulation/Distribution line's daily increment
--    MFM = 0 on a PUBLISHED zero-range bar (high = low: the close's
--    location is undefined — the TA-Lib convention, no flow added);
--    NULL where the range is not published (modes 1 / 3 — no
--    information) or there is no turnover.
--
--  CMF(N) — the Chaikin Money Flow:
--         CMF(N) = sum(ad_mfv) / sum(V)  over the last N rows, in [-1, +1]
--
--  ad_osc — the Chaikin oscillator: EMA3 - EMA10 of the A/D line (the
--  running total of ad_mfv from the code's first valid row; adjust =
--  False, the first value seeding each EMA). A constant shift of the
--  line cancels, so the oscillator is anchor-free.
--
--  THE A/D LINE ITSELF IS NOT STORED. Its level depends on where the
--  history starts, and ONE corrected historical bar shifts every later
--  value — which the append-only incremental build cannot rewrite. The
--  signals engine rebuilds the line in memory with a grouped cumsum of
--  ad_mfv; a reader derives it with sum(ad_mfv) OVER (PARTITION BY code
--  ORDER BY date).
--
--  WINDOWS AND NULL SEMANTICS: every rolling value is computed over
--  the last N VALID rows — a row missing the inputs an indicator needs
--  (no turnover, a synthesized bar) neither counts toward N nor enters
--  the sums, so an interior gap widens the window's calendar span
--  instead of NULLing the N rows after it (the measured alternative, a
--  strict last-N-calendar-rows rule, would blank 10.3% of all ETF rows:
--  37,704 interior no-turnover rows across 543 codes, 2026-12-07). The
--  value ON such a row is NULL; so is a code's warm-up (its first N
--  valid rows) and any window whose weight sums to zero. A security
--  without turnover carries NULL in every indicator column; a close +
--  turnover security carries NULL in ad_mfv / cmf_* / ad_osc.
--
--  Populated by `analysis.mov_ave_spread` (internal money_flow step;
--  incremental upsert by missing dates; --force purges first). No FK —
--  the parent pipeline's INNER JOINs on the base stats tables are the
--  integrity guarantee (the mov_ave family's derived-data design).
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each security-day's volume-weighted money-flow indicators — rolling and month-anchored VWAP, the Money Flow Index, the Chaikin Money Flow and the Accumulation/Distribution money flow volume — gauging whether turnover is accumulating or distributing.
-- tags: vwap, volume weighted average price, 成交量加权平均价, mfi, money flow index, 资金流量指标, cmf, chaikin money flow, chaikin, accumulation distribution, accumulate, 吸筹, accumulative, distribution, 派发, money flow, 资金流向, volume, 成交量, turnover, 成交额, indicators, 技术指标, 量价关系, input mode, ohlcv

-- Drop any prior version so a re-run rebuilds the table from the CREATE
-- below (the registry row re-registers via the runtime upsert_analysis_identity).
DROP TABLE IF EXISTS analysis.mov_ave_money_flow CASCADE;

-- ----------------------------------------------------------------------------
--  Table: analysis.mov_ave_money_flow  (per-security+date money-flow indicators)
-- ----------------------------------------------------------------------------
CREATE TABLE analysis.mov_ave_money_flow (
    sec_type        SMALLINT     NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry 5=macro
    code            TEXT         NOT NULL,
    date            DATE         NOT NULL,

    -- WHICH of the OHLCV inputs the row's source carries (stamped once
    -- at write time): what each indicator needs is a filter on it.
    input_mode      SMALLINT     NOT NULL,  -- label code (static.label_dim 'ohlcv_input'): 0=ohlcv 1=close_volume 2=ohlc_only 3=close_only

    -- VWAP (price units; NULL until the window holds N valid rows)
    vwap_20         NUMERIC(18,6),   -- rolling 20-row VWAP, inclusive of the day
    vwap_60         NUMERIC(18,6),   -- rolling 60-row VWAP (the regime line)
    vwap_month      NUMERIC(18,6),   -- month-anchored VWAP: sums since the calendar month's first row
    vwap_20_sd      NUMERIC(18,6),   -- volume-weighted sigma of the typical price around vwap_20
    vwap_20_dev     NUMERIC(10,6),   -- (close - vwap_20) / vwap_20_sd — the close's extension in sigma

    -- MFI (0..100; NULL until N valid flow rows)
    mfi_6           NUMERIC(10,6),
    mfi_10          NUMERIC(10,6),
    mfi_14          NUMERIC(10,6),   -- the creators' / platform default
    mfi_20          NUMERIC(10,6),

    -- A/D + CMF (NULL without published high/low or turnover)
    ad_mfv          NUMERIC(24,6),   -- the day's money flow volume: MFM * turnover (the A/D line's daily increment, yuan)
    cmf_10          NUMERIC(10,6),   -- sum(ad_mfv) / sum(turnover) over the last 10 rows
    cmf_20          NUMERIC(10,6),   -- ... over 20 rows (the standard period)
    cmf_50          NUMERIC(10,6),   -- ... over 50 rows
    ad_osc          NUMERIC(24,6),   -- Chaikin oscillator: EMA3 - EMA10 of the A/D line (yuan)

    CONSTRAINT pk_mov_ave_money_flow PRIMARY KEY (code, sec_type, date)
) PARTITION BY HASH (code);

-- Native hash partitions (16) keyed by code — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p15
SELECT public.create_hash_partitions('analysis', 'mov_ave_money_flow', 16);


-- sec_type/date access path (2026-12-08, monitor.sql_audit): the shared
-- date-axis probes (DISTINCT date / MAX(date) —
-- _common/pre_check_and_load/missing_dates.py, the step target
-- resolvers) filter sec_type (+ candidate dates), which the code-led PK
-- cannot serve; each probe was a full scan of this table. The probe is
-- candidate-bounded (see missing_dates.py), so this index turns it into
-- a handful of seeks.
CREATE INDEX IF NOT EXISTS idx_mov_ave_money_flow_sec_type_date
    ON analysis.mov_ave_money_flow (sec_type, date);

-- The PK (code, sec_type, date) serves per-code lookups; this index
-- serves the sec_type-leading reads (the signals universe, the daily
-- check, a scoped purge) — the mov_ave_rsi precedent.
CREATE INDEX IF NOT EXISTS idx_mov_ave_money_flow_sec_type_code_date
    ON analysis.mov_ave_money_flow (sec_type, code, date);

-- ----------------------------------------------------------------------------
--  Comments
-- ----------------------------------------------------------------------------
COMMENT ON TABLE  analysis.mov_ave_money_flow             IS 'Money-flow indicators (ETF + Index + Stock + Industry + Macro): rolling 20/60-row + month-anchored VWAP with its sigma band, the Money Flow Index (6/10/14/20), the Chaikin Money Flow (10/20/50), the A/D money flow volume and the Chaikin oscillator. One row per (code, sec_type, date). Volume = trading_amount (成交额); VWAP/MFI need turnover only, CMF/A-D also the published high/low (input_mode says which a row carries). Windows are counted in valid rows (a row without the indicator''s inputs is skipped, not NULLing the rows after it). Populated by analysis.mov_ave_spread (internal money_flow step).';
COMMENT ON COLUMN analysis.mov_ave_money_flow.sec_type    IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf (ETF), 1 = index (CSI-style index), 2 = stock (individual equity), 3 = industry (composite industry), 5 = macro (macro series).';
COMMENT ON COLUMN analysis.mov_ave_money_flow.code        IS 'Ticker. ETFs bare 6-digit (e.g. "510050"); indices bare code (e.g. "000300"); stocks keep their exchange suffix (e.g. "600008.SS").';
COMMENT ON COLUMN analysis.mov_ave_money_flow.date        IS 'Business date (trading day).';
COMMENT ON COLUMN analysis.mov_ave_money_flow.input_mode  IS 'Which of the OHLCV inputs the row''s SOURCE carries (static.label_dim ''ohlcv_input''): 0 = ohlcv (published high/low + turnover), 1 = close_volume (high/low missing or synthesized + turnover), 2 = ohlc_only (no turnover), 3 = close_only. VWAP / MFI are computable on 0-1, CMF / A-D on 0 only.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.vwap_20     IS 'Rolling 20-row volume-weighted average price, inclusive of the day: sum(w*TP)/sum(w) over the last 20 VALID rows with the share-equivalent weight w = turnover / typical price (reproduces the textbook TP x shares form; never sum(TP x turnover), which counts the price level twice). NULL until 20 valid rows or when the window''s weight sums to zero.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.vwap_60     IS 'Rolling 60-row VWAP (the regime line) — same construction as vwap_20. NULL until 60 valid rows.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.vwap_month  IS 'Month-anchored VWAP: the same weighted sums since the calendar month''s first row (the daily-bar anchored VWAP — resets each month).';
COMMENT ON COLUMN analysis.mov_ave_money_flow.vwap_20_sd  IS 'Volume-weighted sigma of the typical price around vwap_20 over the same 20 rows: sqrt(sum(w*TP^2)/sum(w) - vwap_20^2) — the width of the VWAP bands (vwap_20 +/- k * vwap_20_sd). NULL when vwap_20 is.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.vwap_20_dev IS 'The close''s extension from the rolling VWAP in sigma: (close - vwap_20) / vwap_20_sd. Positive = above the volume-weighted average price.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.mfi_6       IS 'Money Flow Index over 6 rows: 100 * P / (P + Ng), P / Ng = the window''s turnover on days the typical price rose / fell (ties count to neither; simple sums). 100 when Ng = 0, 0 when P = 0, NULL until 6 valid flow rows or when both are 0.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.mfi_10      IS 'Money Flow Index over 10 rows — same construction as mfi_6.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.mfi_14      IS 'Money Flow Index over 14 rows — the creators'' (Quong & Soudack) and every platform''s default window; same construction as mfi_6.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.mfi_20      IS 'Money Flow Index over 20 rows — same construction as mfi_6.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.ad_mfv      IS 'The day''s money flow volume (yuan) = ((close - low) - (high - close)) / (high - low) * turnover — the Accumulation/Distribution line''s daily increment. 0 on a published zero-range bar; NULL without published high/low (close + turnover only) or without turnover. The A/D line = its running total (not stored — rebuilt by the signals engine / a window sum).';
COMMENT ON COLUMN analysis.mov_ave_money_flow.cmf_10      IS 'Chaikin Money Flow over 10 rows: sum(ad_mfv) / sum(turnover), in [-1, +1]. NULL until 10 valid rows (published range + turnover).';
COMMENT ON COLUMN analysis.mov_ave_money_flow.cmf_20      IS 'Chaikin Money Flow over 20 rows (the standard period) — same construction as cmf_10. Typically stays within +/- 0.50; > +0.25 / < -0.25 reads as strong buying / selling pressure.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.cmf_50      IS 'Chaikin Money Flow over 50 rows — same construction as cmf_10.';
COMMENT ON COLUMN analysis.mov_ave_money_flow.ad_osc      IS 'Chaikin oscillator (yuan): EMA3 - EMA10 (adjust=False, first value seeded) of the A/D line (the running total of ad_mfv from the code''s first valid row). Anchor-free (a constant shift of the line cancels); > 0 = buying pressure prevailing. NULL before 10 valid rows.';
