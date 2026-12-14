-- ============================================================================
--  Macro Market Regime (外盘传导机制 — 半年度机制) — one row per calendar
--  half-year: is the US → CN overnight pass-through working, and what else
--  changed with it. The study's finding: the pass-through is regime-
--  dependent (it broke in 2024 when CN policy took the wheel), so a
--  correlation without its regime is unreadable.
--
--    Table: analysis.macro_market_regime
--    PK: (date) — unpartitioned, <= ~30 rows (debt_cn_us_spread precedent
--    for small unpartitioned analysis tables)
--
--  POPULATION
--    analysis.macro_analytics (Python module). Per project rule, ALL
--    INSERTs are in Python. REBUILT on every nightly run (wholesale
--    DELETE + COPY — the current half-year's row is year-to-date and every
--    row is a cross-index median that shifts as codes join the universe);
--    --force truncates like the rest. Not built by the on-demand --code
--    run (the per-index tables only).
--
--    RUN SCOPE — the PASSED --codes argument (_common.code_scope.CodeScope):
--    the nightly row is the median over the run's scope (every index code
--    by default); a --codes test run describes the TEST scope only.
--
--  SOURCES
--    analysis.macro_overnight_passthrough (this pipeline's per-day table,
--    read in Python from the frame it just built) + the fetched US /
--    global / CGB session frames.
--
--  METRIC DEFINITIONS (a period = a calendar half-year, keyed by its FIRST
--  trading day; end_date = its last trading day in the data — the current
--  half-year's is the frontier)
--    n_codes / n_sessions = indices with >= MIN_ROWS (60) real-open rows in
--                 the period / distinct CN bar dates in the period.
--    spx_corr_gap_median, spx_corr_close_median, spx_corr_intraday_median,
--    spx_beta_gap_median = the MEDIAN across those indices of the
--                 within-period corr(SPX overnight, open gap / day /
--                 open→close) and beta of the gap.
--    spx_corr_close_share_pos = the share of those indices whose
--                 within-period corr(SPX overnight, day return) is > 0.
--    <driver>_corr_close_median (ixic / dxy / us10 / btc) = the same median
--                 for the other overnight drivers.
--    us10_to_cn10_corr / _beta = the within-period corr / OLS slope of the
--                 CGB 10Y daily change (bp) on the US 10Y overnight change
--                 (bp) over the CGB dates of the period (macro_market_daily
--                 columns) — the rates pass-through.
--    cn_seesaw_corr_median = the median within-period corr(index day
--                 return, CGB 10Y daily change) — the Stock-Bond See-Saw
--                 card's gauge.
--    cn_vol_median_pct = the median across indices of the period's
--                 daily-return standard deviation * sqrt(252) (the CN
--                 realized-vol regime; the pass-through weakens when it is
--                 high).
--    us_spx_us10y_corr / gc_us10y_corr / gc_dxy_corr / btc_ixic_corr = the
--                 period's mean of the 60-session rolling Pearson corr of
--                 the two named US / global DAILY changes (the US stock-
--                 bond, gold-rates, gold-dollar and crypto-NASDAQ
--                 co-movements).
--    term_spread_2s10s_mean_bp / cn_us_spread_10y_mean_pp = the period's
--                 mean 2s10s term spread (bp) and CGB−UST 10Y spread
--                 (percentage points; macro_market_daily columns).
--    curve20_lead_corr_median / curve20_lead_share_pos = the median across
--                 those indices of the within-period Pearson corr(the 2s10s
--                 change 20 rows earlier, the 20-row return) and the share
--                 of indices with it > 0 — the curve lead's period record.
-- ============================================================================

-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The US-to-CN macro transmission regime per calendar half-year (外盘传导机制) — whether the overnight S&P 500 move passed into CN index opens and closes, the rates pass-through from US to CN 10Y yields, and the US stock-bond, gold-dollar and crypto co-movements of the period, as cross-index medians.
-- tags: macro, 宏观, regime, 机制, 市场状态, half year, 半年度, overnight, 隔夜, pass through, 传导, spx, 标普500, correlation, 相关性, median, 中位数, us 10y, 美债十年, cgb 10y, 国债十年, rates pass through, 利率传导, seesaw, 股债跷跷板, realized vol, 波动率, 2s10s, term spread, 期限利差, cn us spread, 中美利差, gold, 黄金, btc, 比特币


CREATE TABLE IF NOT EXISTS analysis.macro_market_regime (
    date                        DATE          NOT NULL,  -- the half-year's first trading day
    end_date                    DATE          NOT NULL,  -- the half-year's last trading day in the data
    n_codes                     INTEGER       NOT NULL,  -- indices with >= 60 real-open rows in the period
    n_sessions                  INTEGER       NOT NULL,  -- distinct CN bar dates in the period

    spx_corr_gap_median         NUMERIC(8,6),   -- median within-period corr(SPX overnight, open gap)
    spx_corr_close_median       NUMERIC(8,6),   -- median within-period corr(SPX overnight, day return)
    spx_corr_intraday_median    NUMERIC(8,6),   -- median within-period corr(SPX overnight, open→close)
    spx_corr_close_share_pos    NUMERIC(6,4),   -- share of indices with corr(SPX overnight, day return) > 0
    spx_beta_gap_median         NUMERIC(12,6),  -- median within-period beta of the open gap on the overnight SPX
    ixic_corr_close_median      NUMERIC(8,6),   -- median within-period corr(day return, IXIC overnight)
    dxy_corr_close_median       NUMERIC(8,6),   -- median within-period corr(day return, DXY overnight)
    us10_corr_close_median      NUMERIC(8,6),   -- median within-period corr(day return, US 10Y change)
    btc_corr_close_median       NUMERIC(8,6),   -- median within-period corr(day return, Bitcoin overnight)

    us10_to_cn10_corr           NUMERIC(8,6),   -- within-period corr(CGB 10Y daily change, US 10Y overnight change)
    us10_to_cn10_beta           NUMERIC(12,6),  -- its OLS slope: CGB 10Y bp per 1 bp of US 10Y
    cn_seesaw_corr_median       NUMERIC(8,6),   -- median within-period corr(index day return, CGB 10Y daily change)
    cn_vol_median_pct         NUMERIC(12,6),  -- median across indices of the period's daily-return std * sqrt(252), %

    us_spx_us10y_corr           NUMERIC(8,6),   -- period mean of the 60-session rolling corr(SPX, US 10Y daily changes)
    gc_us10y_corr               NUMERIC(8,6),   -- ... corr(gold, US 10Y daily changes)
    gc_dxy_corr                 NUMERIC(8,6),   -- ... corr(gold, DXY daily changes)
    btc_ixic_corr               NUMERIC(8,6),   -- ... corr(Bitcoin, IXIC daily changes)

    term_spread_2s10s_mean_bp   NUMERIC(12,4),  -- period mean of the US 2s10s term spread, bp
    cn_us_spread_10y_mean_pp    NUMERIC(12,4),  -- period mean of the CGB − UST 10Y spread, percentage points

    curve20_lead_corr_median    NUMERIC(8,6),   -- median within-period corr(2s10s change 20 rows earlier, the 20-row return)
    curve20_lead_share_pos      NUMERIC(6,4),   -- share of indices with that corr > 0

    CONSTRAINT pk_macro_market_regime PRIMARY KEY (date)
);

CREATE INDEX IF NOT EXISTS idx_macro_market_regime_date
    ON analysis.macro_market_regime (date);

COMMENT ON TABLE  analysis.macro_market_regime IS 'The US-to-CN macro transmission regime per calendar half-year (外盘传导机制), keyed by the half-year first trading day: cross-index medians of the within-period corr of the overnight S&P 500 move with each CN index open gap / day / open→close return, the rates pass-through from the US 10Y overnight change to the CGB 10Y daily change, the stock-bond see-saw, the CN realized-vol regime, the US stock-bond / gold-rates / gold-dollar / crypto-NASDAQ co-movements and the curve lead record. Rebuilt on every analysis.macro_analytics run; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.macro_market_regime.date                     IS 'The calendar half-year first trading day (the period key).';
COMMENT ON COLUMN analysis.macro_market_regime.end_date                 IS 'The half-year last trading day in the data — the frontier for the current half-year.';
COMMENT ON COLUMN analysis.macro_market_regime.n_codes                  IS 'Indices with at least 60 real-open rows in the period (the medians population).';
COMMENT ON COLUMN analysis.macro_market_regime.n_sessions               IS 'Distinct CN index bar dates in the period.';
COMMENT ON COLUMN analysis.macro_market_regime.spx_corr_gap_median      IS 'Median across the period indices of the within-period corr(SPX overnight, open gap) — how much of the overnight move the opens priced.';
COMMENT ON COLUMN analysis.macro_market_regime.spx_corr_close_median    IS 'Median within-period corr(SPX overnight, day return) — what survived into the CN closes.';
COMMENT ON COLUMN analysis.macro_market_regime.spx_corr_intraday_median IS 'Median within-period corr(SPX overnight, open→close).';
COMMENT ON COLUMN analysis.macro_market_regime.spx_corr_close_share_pos IS 'Share of the period indices with within-period corr(SPX overnight, day return) > 0.';
COMMENT ON COLUMN analysis.macro_market_regime.spx_beta_gap_median      IS 'Median within-period beta of the open gap on the overnight SPX (gap log % per 1 log %).';
COMMENT ON COLUMN analysis.macro_market_regime.ixic_corr_close_median   IS 'Median within-period corr(day return, IXIC overnight).';
COMMENT ON COLUMN analysis.macro_market_regime.dxy_corr_close_median    IS 'Median within-period corr(day return, DXY overnight).';
COMMENT ON COLUMN analysis.macro_market_regime.us10_corr_close_median   IS 'Median within-period corr(day return, US 10Y yield change).';
COMMENT ON COLUMN analysis.macro_market_regime.btc_corr_close_median    IS 'Median within-period corr(day return, Bitcoin overnight).';
COMMENT ON COLUMN analysis.macro_market_regime.us10_to_cn10_corr        IS 'Within-period corr(CGB 10Y daily change, US 10Y overnight change) over the period CGB dates — the rates pass-through.';
COMMENT ON COLUMN analysis.macro_market_regime.us10_to_cn10_beta        IS 'OLS slope of the CGB 10Y daily change on the US 10Y overnight change over the period, bp per bp.';
COMMENT ON COLUMN analysis.macro_market_regime.cn_seesaw_corr_median    IS 'Median within-period corr(index day return, CGB 10Y daily change) — the Stock-Bond See-Saw gauge.';
COMMENT ON COLUMN analysis.macro_market_regime.cn_vol_median_pct       IS 'Median across indices of the period daily-return standard deviation * sqrt(252), % — the CN realized-vol regime.';
COMMENT ON COLUMN analysis.macro_market_regime.us_spx_us10y_corr        IS 'Period mean of the 60-session rolling Pearson corr of the SPX and US 10Y daily changes — the US stock-bond co-movement.';
COMMENT ON COLUMN analysis.macro_market_regime.gc_us10y_corr            IS 'Period mean of the 60-session rolling Pearson corr of the gold and US 10Y daily changes.';
COMMENT ON COLUMN analysis.macro_market_regime.gc_dxy_corr              IS 'Period mean of the 60-session rolling Pearson corr of the gold and DXY daily changes.';
COMMENT ON COLUMN analysis.macro_market_regime.btc_ixic_corr            IS 'Period mean of the 60-session rolling Pearson corr of the Bitcoin and IXIC daily changes.';
COMMENT ON COLUMN analysis.macro_market_regime.term_spread_2s10s_mean_bp IS 'Period mean of the US 2s10s term spread known at the CN open, bp.';
COMMENT ON COLUMN analysis.macro_market_regime.cn_us_spread_10y_mean_pp IS 'Period mean of the CGB − UST 10Y spread, percentage points (the 中美利差).';
COMMENT ON COLUMN analysis.macro_market_regime.curve20_lead_corr_median IS 'Median within-period Pearson corr(the 2s10s change 20 rows earlier, the 20-row return close[t-20]→close[t]) — the curve lead record.';
COMMENT ON COLUMN analysis.macro_market_regime.curve20_lead_share_pos   IS 'Share of the period indices with that corr > 0.';
