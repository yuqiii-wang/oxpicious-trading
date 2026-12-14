-- ============================================================================
--  Macro Market Daily (外盘与利率日度传导) — one row per ChinaBond treasury
--  curve date: the US / global overnight moves into that CN day, the CN
--  rates answers, and the two cross-market gauges read daily — the US → CN
--  10Y rates pass-through and the COMEX → SGE gold pass-through.
--
--    Table: analysis.macro_market_daily
--    PK: (date) — unpartitioned (~250 rows/year; debt_cn_us_spread
--    precedent for small unpartitioned analysis tables)
--
--  POPULATION
--    analysis.macro_analytics (Python module). Per project rule, ALL
--    INSERTs are in Python. REBUILT on every nightly run (wholesale DELETE
--    + COPY — the rolling correlations are restated at every new row);
--    --force truncates like the rest. Not built by the on-demand --code
--    run (the per-index tables only).
--
--  SOURCES (read via database/sql_views/analysis/macro_analytics/fetch/
--  templates)
--      cgb_curve   — stats.debt_treasury (cb_10y, cb_30y): the row grain.
--      us_index    — stats.us_index closes: SPX, IXIC, DXY.
--      us_treasury — stats.us_treasury: us_2y, us_10y, term_spread_2s10s.
--      macro_daily — stats.macro_basic_stats closes: GC, SI, CL, BTC,
--                    Au99.99, Ag99.99.
--      omo_7d_rate — stats.debt_omo: the 7D reverse-repo rate.
--      repo_fixing — stats.debt_repo_fixing.fdr_007.
--      repo_outstanding — stats.debt_repo.repo_cumulative (亿元).
--
--  METRIC DEFINITIONS (log % / bp as in macro_overnight_passthrough; the
--  SAME timing rule: an overnight window = the driver's sessions labelled
--  in [prev row date, date))
--    *_overnight_pct / us10_overnight_bp / us2_overnight_bp
--                 = the driver's change over its sessions labelled in
--                   [prev row date, date); NULL when it holds no session.
--    cn10_day_bp / cn30_day_bp = 100 * (cb_10y − prev cb_10y) over the
--                   table's consecutive rows.
--    pt_corr_120 / pt_corr_250 / pt_beta_250 = Pearson corr / OLS slope of
--                   (cn10_day_bp on us10_overnight_bp) over the trailing
--                   120 / 250 rows, pairwise-complete (>= half the window
--                   pairs). THE rates pass-through: how much of the US 10Y
--                   overnight move the CGB 10Y repeats the same day.
--    cn_us_spread_10y = cb_10y − the latest us_10y labelled BEFORE the
--                   date (percentage points) — the 中美利差 at the CN open.
--    sge_ret_pct / sge_ret_ag_pct = the SGE Au99.99 / Ag99.99 day return,
--                   log % (CN calendar — same date).
--    au_corr_120 / au_beta_120 = corr / OLS slope of (sge_ret_pct on
--                   gc_overnight_pct) over the trailing 120 rows — the
--                   COMEX → SGE gold pass-through; ag_corr_120 /
--                   ag_beta_120 the same for silver (sge_ret_ag_pct on
--                   si_overnight_pct).
--    d2s10s_20d_bp   = trailing 20-row change of the US 2s10s term spread
--                   known at the CN open, bp.
--    fdr007_omo7d_gap_bp = 100 * (FDR007 − the latest 7D OMO rate on or
--                   before the date) — the money-market tightness to the
--                   policy rate.
--    repo_outstanding = the latest stats.debt_repo.repo_cumulative on
--                   or before the date (元, yuan) — the PBoC liquidity stance.
-- ============================================================================

-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The daily US and global macro moves into each CN trading day with the CN rates answers (外盘与利率日度传导) — overnight S&P 500 / NASDAQ / dollar / gold / oil / Bitcoin / Treasury moves, CGB yield changes, the rolling US-to-CN 10Y rates pass-through, the COMEX-to-SGE gold / silver pass-through and the CN-US 10Y spread.
-- tags: macro, 宏观, daily, 日度, overnight, 隔夜, us 10y, 美债十年, cgb 10y, 国债十年, rates pass through, 利率传导, cn us spread, 中美利差, gold, 黄金, silver, 白银, sge, 上海黄金交易所, au9999, ag9999, gold pass through, 黄金传导, 2s10s, term spread, 期限利差, fdr007, omo, 逆回购, liquidity, 流动性, dxy, 美元指数, brent, 原油, 油价


CREATE TABLE IF NOT EXISTS analysis.macro_market_daily (
    date                    DATE          NOT NULL,  -- ChinaBond treasury curve date

    spx_overnight_pct       NUMERIC(12,6),  -- SPX change over its sessions labelled in [prev row date, date), log %
    ixic_overnight_pct      NUMERIC(12,6),  -- IXIC overnight window, log %
    dxy_overnight_pct       NUMERIC(12,6),  -- DXY overnight window, log %
    btc_overnight_pct       NUMERIC(12,6),  -- Bitcoin overnight window, log %
    gc_overnight_pct        NUMERIC(12,6),  -- COMEX gold overnight window, log %
    si_overnight_pct        NUMERIC(12,6),  -- COMEX silver overnight window, log %
    cl_overnight_pct        NUMERIC(12,6),  -- crude oil overnight window, log %
    us10_overnight_bp       NUMERIC(12,6),  -- US 10Y yield change over its sessions in the window, bp
    us2_overnight_bp        NUMERIC(12,6),  -- US 2Y yield change over its sessions in the window, bp

    cn10_day_bp             NUMERIC(12,6),  -- 100 * (cb_10y − prev cb_10y), bp
    cn30_day_bp             NUMERIC(12,6),  -- 100 * (cb_30y − prev cb_30y), bp

    pt_corr_120             NUMERIC(8,6),   -- corr(cn10_day_bp, us10_overnight_bp), trailing 120 rows
    pt_corr_250             NUMERIC(8,6),   -- ... trailing 250 rows — THE rates pass-through
    pt_beta_250             NUMERIC(12,6),  -- its OLS slope, CGB 10Y bp per 1 bp of US 10Y

    cn_us_spread_10y        NUMERIC(12,6),  -- cb_10y − the latest us_10y labelled before the date, percentage points

    sge_ret_pct             NUMERIC(12,6),  -- SGE Au99.99 day return, log %
    sge_ret_ag_pct          NUMERIC(12,6),  -- SGE Ag99.99 day return, log %
    au_corr_120             NUMERIC(8,6),   -- corr(sge_ret_pct, gc_overnight_pct), trailing 120 rows
    au_beta_120             NUMERIC(12,6),  -- its OLS slope, SGE gold log % per 1 log % of COMEX gold
    ag_corr_120             NUMERIC(8,6),   -- corr(sge_ret_ag_pct, si_overnight_pct), trailing 120 rows
    ag_beta_120             NUMERIC(12,6),  -- its OLS slope, SGE silver log % per 1 log % of COMEX silver

    d2s10s_20d_bp           NUMERIC(12,6),  -- trailing 20-row change of the US 2s10s spread known at the CN open, bp

    fdr007_omo7d_gap_bp     NUMERIC(12,6),  -- 100 * (FDR007 − the latest 7D OMO rate), bp
    repo_outstanding        NUMERIC(18,4),  -- the latest reverse-repo outstanding balance (元)

    CONSTRAINT pk_macro_market_daily PRIMARY KEY (date)
);

CREATE INDEX IF NOT EXISTS idx_macro_market_daily_date
    ON analysis.macro_market_daily (date);

COMMENT ON TABLE  analysis.macro_market_daily IS 'The daily US and global macro moves into each ChinaBond curve date with the CN rates answers (外盘与利率日度传导): the overnight S&P 500 / IXIC / dollar / Bitcoin / gold / silver / crude moves and US 2Y / 10Y yield changes over the sessions labelled in [prev row date, date), the CGB 10Y / 30Y daily changes, the rolling US-to-CN 10Y rates pass-through, the CGB − UST 10Y spread, the SGE Au99.99 / Ag99.99 returns and their rolling COMEX gold / silver pass-through, the 2s10s change and the OMO / repo liquidity gauges. Rebuilt on every analysis.macro_analytics run; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.macro_market_daily.date                IS 'ChinaBond treasury curve date (stats.debt_treasury) — the row grain.';
COMMENT ON COLUMN analysis.macro_market_daily.spx_overnight_pct   IS 'S&P 500 change over its sessions labelled in [prev row date, date), log %; NULL when the window holds no US session.';
COMMENT ON COLUMN analysis.macro_market_daily.ixic_overnight_pct  IS 'IXIC overnight window, log %.';
COMMENT ON COLUMN analysis.macro_market_daily.dxy_overnight_pct   IS 'DXY overnight window, log %.';
COMMENT ON COLUMN analysis.macro_market_daily.btc_overnight_pct   IS 'Bitcoin overnight window, log %.';
COMMENT ON COLUMN analysis.macro_market_daily.gc_overnight_pct    IS 'COMEX gold overnight window, log %.';
COMMENT ON COLUMN analysis.macro_market_daily.si_overnight_pct    IS 'COMEX silver overnight window, log %.';
COMMENT ON COLUMN analysis.macro_market_daily.cl_overnight_pct    IS 'Crude oil overnight window, log %.';
COMMENT ON COLUMN analysis.macro_market_daily.us10_overnight_bp    IS 'US 10Y par yield change over its sessions in the window, bp (up = yields rising).';
COMMENT ON COLUMN analysis.macro_market_daily.us2_overnight_bp     IS 'US 2Y par yield change over its sessions in the window, bp.';
COMMENT ON COLUMN analysis.macro_market_daily.cn10_day_bp          IS '100 * (cb_10y − prev cb_10y) over the table consecutive rows, bp.';
COMMENT ON COLUMN analysis.macro_market_daily.cn30_day_bp          IS '100 * (cb_30y − prev cb_30y), bp.';
COMMENT ON COLUMN analysis.macro_market_daily.pt_corr_120          IS 'Pearson corr(cn10_day_bp, us10_overnight_bp) over the trailing 120 rows, pairwise-complete, >= 60 pairs.';
COMMENT ON COLUMN analysis.macro_market_daily.pt_corr_250          IS 'The same over the trailing 250 rows — THE rates pass-through: how much of the US 10Y overnight move the CGB 10Y repeats the same day.';
COMMENT ON COLUMN analysis.macro_market_daily.pt_beta_250          IS 'OLS slope of cn10_day_bp on us10_overnight_bp over the trailing 250 rows, CGB 10Y bp per 1 bp of US 10Y.';
COMMENT ON COLUMN analysis.macro_market_daily.cn_us_spread_10y     IS 'cb_10y − the latest us_10y labelled before the date, percentage points (the 中美利差 at the CN open).';
COMMENT ON COLUMN analysis.macro_market_daily.sge_ret_pct          IS 'SGE Au99.99 day return, log % (CN calendar — same date).';
COMMENT ON COLUMN analysis.macro_market_daily.sge_ret_ag_pct       IS 'SGE Ag99.99 day return, log % (CN calendar — same date).';
COMMENT ON COLUMN analysis.macro_market_daily.au_corr_120          IS 'Pearson corr(sge_ret_pct, gc_overnight_pct) over the trailing 120 rows — the COMEX → SGE gold pass-through.';
COMMENT ON COLUMN analysis.macro_market_daily.au_beta_120          IS 'OLS slope of sge_ret_pct on gc_overnight_pct over the trailing 120 rows, SGE gold log % per 1 log % of COMEX gold.';
COMMENT ON COLUMN analysis.macro_market_daily.ag_corr_120          IS 'Pearson corr(sge_ret_ag_pct, si_overnight_pct) over the trailing 120 rows — the COMEX → SGE silver pass-through.';
COMMENT ON COLUMN analysis.macro_market_daily.ag_beta_120          IS 'OLS slope of sge_ret_ag_pct on si_overnight_pct over the trailing 120 rows, SGE silver log % per 1 log % of COMEX silver.';
COMMENT ON COLUMN analysis.macro_market_daily.d2s10s_20d_bp        IS 'Trailing 20-row change of the US 2s10s term spread known at the CN open, bp.';
COMMENT ON COLUMN analysis.macro_market_daily.fdr007_omo7d_gap_bp  IS '100 * (FDR007 − the latest 7D OMO reverse-repo rate on or before the date), bp — the money-market tightness to the policy rate.';
COMMENT ON COLUMN analysis.macro_market_daily.repo_outstanding     IS 'The latest stats.debt_repo.repo_cumulative on or before the date, in yuan (元) — the PBoC reverse-repo liquidity stance.';
