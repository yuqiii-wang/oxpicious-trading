-- ============================================================================
--  Macro Overnight Pass-Through (隔夜外盘传导) — one row per (index, trading
--  day with a REAL open): how much of the US / global overnight session the
--  CN index priced at its open, and whether the rest of the day kept it.
--
--    Table: analysis.macro_overnight_passthrough
--    PK: (code, date) — unpartitioned (every index code with real opens ×
--    up to ~1.7k rows; debt_stock_bond_seesaw precedent)
--
--  THE TIMING RULE (the study's core finding — the 2026-12-05 macro
--  regions guide, section 6.1): every US / global bar carries its US /
--  UTC TRADE DATE as `date` and closes in the Beijing early morning of the
--  NEXT calendar day. For a CN date d the information known at the CN open
--  is therefore the sessions labelled u with prev_date <= u < d, where
--  prev_date is the index's OWN previous bar date. A same-date join reads
--  7–11 hours of look-ahead; the overnight window never does.
--
--  POPULATION
--    analysis.macro_analytics (Python module). Per project rule, ALL
--    INSERTs are in Python — no raw INSERT...SELECT SQL in this file.
--    Incremental by missing (code, date) keys — an interior backfill
--    restates the code's rows forward; --force truncates and regenerates.
--
--    RUN SCOPE — never a constant in the pipeline: the PASSED --codes
--    argument (_common.code_scope.CodeScope)
--      default (nightly)  EVERY index code — the sec_type's universe
--                         resolved at run time
--      --codes test      the named TEST scope (test runs only)
--      --code CODE       the Macro page's on-demand build button: ONE
--                         index — any index — with every row of the code
--                         upserted
--    Rows exist only for bars with a REAL open (not is_ohl_estimated, not
--    the synthetic open = prev close flat bar): an index whose opens are
--    all estimated / synthetic has no rows.
--
--  SOURCES (read via database/sql_views/analysis/macro_analytics/fetch/
--  templates):
--      index_bars  — stats.index_basic_stats (open, high, low, close,
--                    is_ohl_estimated) for the run's code scope.
--      us_index    — stats.us_index closes: SPX, IXIC, DXY.
--      us_treasury — stats.us_treasury: us_2y, us_10y, term_spread_2s10s.
--      macro_daily — stats.macro_basic_stats closes: GC, SI, CL, NG, BTC,
--                    ETH, Au99.99, Ag99.99.
--
--  METRIC DEFINITIONS (returns are LOG returns — pct = 100 * log ratio;
--  bp = 100 * the difference of a yield in %; every column reads rows up
--  to its own date only — point-in-time)
--    spx_overnight_pct / ixic_overnight_pct / dxy_overnight_pct /
--    gc_overnight_pct / btc_overnight_pct / us10_overnight_bp
--                 = the driver's change over ITS sessions labelled in
--                   [prev_date, date). NULL when the window holds no
--                   session of that driver (a US holiday) — no information.
--                   us10_overnight_bp is the CHANGE of the 10Y UST yield
--                   (up = yields rising).
--    open_gap_pct  = 100 * log(open / prev close) — the CN open's
--                   reception of the overnight move.
--    ret_pct       = 100 * log(close / prev close) — the full day.
--    intraday_pct  = 100 * log(close / open) — the day AFTER the open.
--    corr_gap_W    = Pearson corr of (spx_overnight_pct, open_gap_pct) over
--                   the trailing W rows of this table (W = 60 / 120 / 250),
--                   pairwise-complete, >= W/2 pairs. THE pass-through
--                   gauge: how much of the overnight move the open prices.
--    beta_gap_W    = cov / var(spx_overnight_pct) over the same pairs — the
--                   open gap in log % per 1 log % of overnight SPX.
--    corr_close_W  = corr of (spx_overnight_pct, ret_pct) — what survives
--                   into the CN close (the tradable part).
--    corr_intraday_W = corr of (spx_overnight_pct, intraday_pct) — the
--                   continuation (> 0) or fade (< 0) of the priced-in move.
--    corr_gap_1260 / beta_gap_1260 / corr_close_1260 / corr_intraday_1260
--                 = the same over the row's whole history so far
--                   (>= 120 pairs) — the "since 2020" reading.
--    corr_close_1260_<driver> = the 5y cap window's corr of ret_pct with the other
--                   overnight drivers (ixic, dxy, us10, gc, btc).
--    ytd_corr_gap / ytd_corr_close = inside the calendar year through the
--                   row (>= 20 pairs); a year's LAST row carries its
--                   full-year value, the current year's is year-to-date.
--    d2s10s_20d_bp = trailing 20-row change of the US 2s10s term spread
--                   (us_10y − us_2y) as known at the CN open — the latest
--                   UST session labelled before the date, less the one 20
--                   rows earlier.
--    lead_corr_250 / lead_corr_1260 = Pearson corr of (the 2s10s change 20
--                   rows EARLIER, the 20-row return close[t-20] → close[t])
--                   over the trailing 250 rows (>= 125 pairs) / the 5y cap
--                   window (trailing 1260 rows, >= 630 pairs)
--                   (>= 250 pairs): the curve lead's track record on CLOSED
--                   windows only (no look-ahead). POSITIVE = a steepening
--                   US curve led CN indices higher over the next 20 rows.
-- ============================================================================

-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The overnight pass-through from US and global sessions into each CN index's open, day and intraday return (隔夜外盘传导) — how much of the overnight S&P 500 move the open prices, what survives into the close, and the 2s10s curve lead's rolling track record.
-- tags: macro, 宏观, overnight, 隔夜, pass through, 传导, spx, 标普500, nasdaq, 纳指, dxy, 美元指数, us 10y, 美债十年, gold, 黄金, btc, 比特币, open gap, 跳空, 高开低开, correlation, 相关性, beta, global markets, 外盘, us market, 美股, 2s10s, term spread, 期限利差, curve lead, index, 指数


CREATE TABLE IF NOT EXISTS analysis.macro_overnight_passthrough (
    code                    TEXT          NOT NULL,
    date                    DATE          NOT NULL,

    close                   NUMERIC(14,4) NOT NULL,  -- the day's close (log return base)

    spx_overnight_pct       NUMERIC(12,6),  -- SPX change over its sessions labelled in [prev_date, date), log %
    ixic_overnight_pct      NUMERIC(12,6),  -- NASDAQ 100 (IXIC) overnight window, log %
    dxy_overnight_pct       NUMERIC(12,6),  -- US dollar index overnight window, log %
    us10_overnight_bp       NUMERIC(12,6),  -- US 10Y Treasury yield change over its sessions in the window, bp (up = yields rising)
    gc_overnight_pct        NUMERIC(12,6),  -- COMEX gold overnight window, log %
    btc_overnight_pct       NUMERIC(12,6),  -- Bitcoin overnight window, log %

    open_gap_pct             NUMERIC(14,6) NOT NULL,  -- 100 * log(open / prev close)
    ret_pct                  NUMERIC(14,6) NOT NULL,  -- 100 * log(close / prev close)
    intraday_pct             NUMERIC(14,6) NOT NULL,  -- 100 * log(close / open)

    corr_gap_60              NUMERIC(8,6),   -- corr(SPX overnight, open gap), trailing 60 rows
    corr_gap_120             NUMERIC(8,6),   -- ... trailing 120 rows
    corr_gap_250             NUMERIC(8,6),   -- ... trailing 250 rows — THE pass-through gauge
    beta_gap_60              NUMERIC(12,6),  -- gap log % per 1 log % of overnight SPX, trailing 60 rows
    beta_gap_120             NUMERIC(12,6),
    beta_gap_250             NUMERIC(12,6),
    corr_close_60            NUMERIC(8,6),   -- corr(SPX overnight, day return), trailing 60 rows
    corr_close_120           NUMERIC(8,6),
    corr_close_250           NUMERIC(8,6),   -- what survives into the close — the tradable part
    corr_intraday_60         NUMERIC(8,6),   -- corr(SPX overnight, open→close), trailing 60 rows
    corr_intraday_120        NUMERIC(8,6),
    corr_intraday_250        NUMERIC(8,6),   -- > 0 continuation, < 0 fade of the priced-in move

    corr_gap_1260             NUMERIC(8,6),   -- corr(SPX overnight, open gap) over the trailing 1260 rows, >= 630 pairs
    beta_gap_1260             NUMERIC(12,6),  -- the 5y cap window's beta of the gap on the overnight SPX
    corr_close_1260           NUMERIC(8,6),   -- the 5y cap window's corr(SPX overnight, day return)
    corr_intraday_1260        NUMERIC(8,6),   -- the 5y cap window's corr(SPX overnight, open→close)
    corr_close_ixic_1260      NUMERIC(8,6),   -- the 5y cap window's corr(day return, IXIC overnight)
    corr_close_dxy_1260       NUMERIC(8,6),   -- the 5y cap window's corr(day return, DXY overnight)
    corr_close_us10_1260      NUMERIC(8,6),   -- the 5y cap window's corr(day return, US 10Y yield change)
    corr_close_gc_1260        NUMERIC(8,6),   -- the 5y cap window's corr(day return, gold overnight)
    corr_close_btc_1260       NUMERIC(8,6),   -- the 5y cap window's corr(day return, Bitcoin overnight)

    ytd_corr_gap             NUMERIC(8,6),   -- calendar-year-to-date corr(SPX overnight, open gap), >= 20 pairs
    ytd_corr_close           NUMERIC(8,6),   -- calendar-year-to-date corr(SPX overnight, day return)

    d2s10s_20d_bp            NUMERIC(12,6),  -- trailing 20-row change of the US 2s10s spread known at the CN open, bp
    lead_corr_250            NUMERIC(8,6),   -- corr(2s10s change 20 rows earlier, the 20-row return close[t-20]→close[t]), trailing 250 rows
    lead_corr_1260            NUMERIC(8,6),   -- the same over the 5y cap window (>= 630 pairs)

    CONSTRAINT pk_macro_overnight_passthrough PRIMARY KEY (code, date)
);

CREATE INDEX IF NOT EXISTS idx_macro_overnight_passthrough_date
    ON analysis.macro_overnight_passthrough (date);

COMMENT ON TABLE  analysis.macro_overnight_passthrough IS 'The overnight pass-through from US and global sessions into each CN index (隔夜外盘传导), one row per (index, trading day with a REAL open): the US / global drivers change over the sessions labelled in [prev bar date, date) — the information known at the CN open (a same-date join is 7–11 hours of look-ahead) — against the index open gap, day and intraday log returns, with trailing / 5y-cap-window / year-to-date pass-through correlations and the 2s10s curve lead rolling track record. Built by analysis.macro_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.code              IS 'Index code (stats.index_basic_stats) — the run scope passed as --codes / --code, never a constant.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.date              IS 'The index trading day. Every driver column reads only sessions labelled BEFORE this date (the timing rule).';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.close             IS 'The day close (stats.index_basic_stats.close), the base of the log returns.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.spx_overnight_pct IS 'S&P 500 change over its sessions labelled in [prev bar date, date), 100 * log ratio. NULL when the window holds no US session (a US holiday) — no information.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.ixic_overnight_pct IS 'IXIC overnight window, log % (same window rule).';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.dxy_overnight_pct IS 'US dollar index overnight window, log %.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.us10_overnight_bp IS 'US 10Y Treasury par yield change over its sessions in the window, bp (100 * the difference in %). POSITIVE = US yields rose overnight.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.gc_overnight_pct  IS 'COMEX gold overnight window, log %.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.btc_overnight_pct IS 'Bitcoin overnight window, log %.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.open_gap_pct      IS '100 * log(open / prev close) — the CN open reception of the overnight move.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.ret_pct           IS '100 * log(close / prev close) — the full-day return.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.intraday_pct      IS '100 * log(close / open) — the day AFTER the open.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_gap_60       IS 'Pearson corr of (spx_overnight_pct, open_gap_pct) over the trailing 60 rows of this table per index, pairwise-complete, >= 30 pairs.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_gap_120      IS 'The same over the trailing 120 rows, >= 60 pairs.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_gap_250      IS 'The same over the trailing 250 rows, >= 125 pairs — THE pass-through gauge: how much of the overnight S&P 500 move the open prices.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.beta_gap_60       IS 'cov / var(spx_overnight_pct) over the trailing 60 rows — the open gap in log % per 1 log % of overnight SPX.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.beta_gap_120      IS 'The same over the trailing 120 rows.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.beta_gap_250      IS 'The same over the trailing 250 rows.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_close_60     IS 'Pearson corr of (spx_overnight_pct, ret_pct) over the trailing 60 rows — what survives of the overnight move into the CN close.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_close_120    IS 'The same over the trailing 120 rows.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_close_250    IS 'The same over the trailing 250 rows — the tradable part of the pass-through.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_intraday_60   IS 'Pearson corr of (spx_overnight_pct, intraday_pct) over the trailing 60 rows — > 0 the priced-in move continues intraday, < 0 it fades.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_intraday_120  IS 'The same over the trailing 120 rows.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_intraday_250  IS 'The same over the trailing 250 rows.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_gap_1260       IS 'Corr(SPX overnight, open gap) over the trailing 1260 rows (5y lookback cap, 2026-12-15) ending at the date, >= 630 pairs — the "since 2020" reading.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.beta_gap_1260      IS 'The 5y cap window''s beta of the open gap on the overnight SPX (trailing 1260 rows).';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_close_1260    IS 'The 5y cap window''s corr(SPX overnight, day return) (trailing 1260 rows).';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_intraday_1260  IS 'The 5y cap window''s corr(SPX overnight, open→close) (trailing 1260 rows).';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_close_ixic_1260 IS 'The 5y cap window''s corr(day return, IXIC overnight) — the growth / tech leg of the US session.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_close_dxy_1260 IS 'The 5y cap window''s corr(day return, DXY overnight) (trailing 1260 rows).';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_close_us10_1260 IS 'The 5y cap window''s corr(day return, US 10Y yield change) — the US rates leg.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_close_gc_1260  IS 'The 5y cap window''s corr(day return, gold overnight) (trailing 1260 rows).';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.corr_close_btc_1260 IS 'The 5y cap window''s corr(day return, Bitcoin overnight) — the risk appetite leg.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.ytd_corr_gap       IS 'Corr(SPX overnight, open gap) inside the calendar year through the row, >= 20 pairs; a year last row carries its full-year value.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.ytd_corr_close    IS 'Calendar-year-to-date corr(SPX overnight, day return), >= 20 pairs.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.d2s10s_20d_bp     IS 'Trailing 20-row change of the US 2s10s term spread (us_10y − us_2y) known at the CN open, bp — the latest UST session labelled before the date less the one 20 rows earlier.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.lead_corr_250      IS 'Pearson corr of (the 2s10s change 20 rows earlier, the 20-row return close[t-20] → close[t]) over the trailing 250 rows, >= 125 pairs — the curve lead track record on closed windows only; POSITIVE = a steepening US curve led the index higher over the next 20 rows.';
COMMENT ON COLUMN analysis.macro_overnight_passthrough.lead_corr_1260     IS 'The lead corr over the 5y cap window (trailing 1260 rows, >= 630 pairs).';
