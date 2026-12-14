-- ============================================================================
--  Reconstruction Views
--  Create views that JOIN split tables to reconstruct the original table structure.
--  These views can be queried exactly like the original tables from schema.sql.
-- ============================================================================

-- ----------------------------------------------------------------------------
-- View: v_debt_daily
--   Reconstructs the legacy debt table via JOIN on date
--   DROP first because CREATE OR REPLACE VIEW cannot insert columns in the
--   middle of an existing column list (only append). This is a leaf view —
--   nothing else depends on it.
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS stats.v_debt_daily;
CREATE OR REPLACE VIEW stats.v_debt_daily AS
SELECT
    i.date,
    -- PBoC OMO
    o.omo_rate,
    o.omo_quantity,
    o.omo_tenor_days,
    o.omo_tenor_label,
    o.omo_all_rates,
    o.omo_all_tenors,
    o.omo_all_quantities,
    o.omo_dur_qty_pairs,
    o.omo_rate_1d,
    o.omo_quantity_1d,
    -- Reverse-repo lifecycle
    r.repo_start_quantity,
    r.repo_end_quantity,
    r.repo_net_injection,
    r.repo_cumulative,
    -- Outright repo
    orp.outright_repo_marker,
    orp.outright_repo_quantity,
    orp.outright_repo_tenor_days,
    orp.outright_repo_tenor_label,
    orp.outright_repo_serial,
    -- MLF
    m.mlf_marker,
    m.mlf_quantity,
    m.mlf_rate,
    m.mlf_tenor_days,
    m.mlf_tenor_label,
    m.mlf_serial,
    -- SHIBOR
    s.shibor_o_n,
    s.shibor_1w,
    s.shibor_2w,
    s.shibor_1m,
    s.shibor_3m,
    s.shibor_6m,
    s.shibor_9m,
    s.shibor_1y,
    -- Repo fixing rates (回购定盘利率 FR/FDR)
    rf.fr_001,
    rf.fr_007,
    rf.fr_014,
    rf.fdr_001,
    rf.fdr_007,
    rf.fdr_014,
    -- Treasury yield curve
    t.cb_0d,
    t.cb_1m,
    t.cb_2m,
    t.cb_3m,
    t.cb_6m,
    t.cb_9m,
    t.cb_1y,
    t.cb_2y,
    t.cb_3y,
    t.cb_5y,
    t.cb_7y,
    t.cb_10y,
    t.cb_15y,
    t.cb_20y,
    t.cb_30y,
    t.cb_40y,
    t.cb_50y,
    t.cb_all,
    t.cb_short,
    t.cb_long,
    -- Treasury term spreads (tenor − 1Y)
    t.term_spread_2y,
    t.term_spread_3y,
    t.term_spread_5y,
    t.term_spread_7y,
    t.term_spread_10y,
    t.term_spread_15y,
    t.term_spread_20y,
    t.term_spread_30y,
    t.term_spread_40y,
    t.term_spread_50y,
    t.term_spread_long,
    -- LPR (monthly)
    l.lpr_1y,
    l.lpr_5y
FROM stats.debt_calendar i
LEFT JOIN stats.debt_omo o ON i.date = o.date
LEFT JOIN stats.debt_repo r ON i.date = r.date
LEFT JOIN stats.debt_outright_repo orp ON i.date = orp.date
LEFT JOIN stats.debt_mlf m ON i.date = m.date
LEFT JOIN stats.debt_repo_fixing rf ON i.date = rf.date
LEFT JOIN stats.debt_shibor s ON i.date = s.date
LEFT JOIN stats.debt_treasury t ON i.date = t.date
LEFT JOIN stats.debt_lpr l ON i.date = l.date;

COMMENT ON VIEW stats.v_debt_daily IS 'Reconstructed debt daily view: JOIN of debt_calendar (the session calendar) + all debt sub-tables (PBoC ops, repo fixings FR/FDR, SHIBOR, ChinaBond curves, LPR) — one row per session.';

-- ----------------------------------------------------------------------------
-- View: v_etf_margin
--   Reconstructs original etf_margin table via JOIN on (date, code)
--   DROP first because CREATE OR REPLACE VIEW cannot insert columns in the
--   middle of an existing column list (only append). These reconstruction
--   views are leaf views — nothing else depends on them.
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS stats.v_etf_margin;
CREATE OR REPLACE VIEW stats.v_etf_margin AS
SELECT
    i.date,
    i.code,
    i.name,
    -- Raw OHLCV
    o.prev_close,
    o.open,
    o.high,
    o.low,
    o.close,
    o.pct_change,
    o.eps,
    o.is_ohl_estimated,
    o.has_intraday_5mins,
    -- Adjustment
    a.cum_split_factor,
    a.is_split_event_day,
    a.action_type,
    a.implied_dividend_per_share,
    a.cum_dividend_per_share,
    a.adj_prev_close,
    a.adj_open,
    a.adj_high,
    a.adj_low,
    a.adj_close,
    -- Technical
    t.ma5,
    t.ma5_ratio,
    t.ma20,
    t.ma60,
    t.ma120,
    t.ma252,
    t.ema6,
    t.ema9,
    t.ema12,
    t.ema20,
    t.ema26,
    t.ema60,
    t.ema120,
    t.ema252,
    t.macd_line,
    t.macd_signal,
    t.macd_hist,
    t.trading_amt_per_pct_change,
    -- Liquidity & margin
    lm.trading_shares,
    lm.trading_amount,
    lm.rz_buy,
    lm.rz_balance,
    lm.rq_sell_qty,
    lm.rq_balance_qty,
    lm.rq_balance_amt,
    lm.total_balance
FROM stats.etf_identity i
LEFT JOIN stats.etf_basic_stats o ON i.date = o.date AND i.code = o.code
LEFT JOIN stats.etf_adjustment a ON i.date = a.date AND i.code = a.code
LEFT JOIN stats.etf_tech_stats t ON i.date = t.date AND i.code = t.code
LEFT JOIN stats.etf_liquidity_margin lm ON i.date = lm.date AND i.code = lm.code;

COMMENT ON VIEW stats.v_etf_margin IS 'Reconstructed etf_margin view: JOIN of etf_identity + all ETF sub-tables.';

-- ----------------------------------------------------------------------------
-- View: v_options_quote
--   Reconstructs original options_quote table via JOIN on (date, contract_code)
--   DROP first (see v_etf_margin note re: column insertion).
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS stats.v_options_quote;
CREATE OR REPLACE VIEW stats.v_options_quote AS
SELECT
    i.date,
    i.contract_code,
    i.contract_name,
    i.exchange,
    -- Terms
    t.underlying_code,
    t.underlying_name,
    t.underlying_target_type,
    t.option_type,
    t.expiry_month,
    t.expiry_date,
    t.days_to_expiry,
    -- Strike
    s.strike_str,
    s.strike_price_raw,
    s.strike_price,
    s.has_a_suffix,
    -- Settlement
    st.prev_settle,
    st.close,
    st.settle,
    st.pct_change,
    st.prev_settle_norm,
    st.close_norm,
    st.settle_norm,
    st.underlying_close,
    st.moneyness_ratio,
    -- Greeks
    g.implied_vol,
    g.delta,
    g.theta,
    g.gamma,
    g.vega,
    g.rho,
    -- Volume & OI
    vo.volume,
    vo.volume_wan,
    vo.open_interest,
    vo.open_interest_wan,
    vo.amount,
    -- Aggregate
    a.total_volume_underlying,
    a.total_oi_underlying,
    a.volume_pct,
    a.open_interest_pct,
    a.oi_call_put_ratio,
    a.vol_call_put_ratio,
    a.open_interest_call,
    a.open_interest_put,
    a.volume_call,
    a.volume_put,
    a.oi_total_call_put_ratio
FROM stats.options_identity i
LEFT JOIN stats.options_terms t ON i.date = t.date AND i.contract_code = t.contract_code
LEFT JOIN stats.options_strike s ON i.date = s.date AND i.contract_code = s.contract_code
LEFT JOIN stats.options_settlement st ON i.date = st.date AND i.contract_code = st.contract_code
LEFT JOIN stats.options_greeks g ON i.date = g.date AND i.contract_code = g.contract_code
LEFT JOIN stats.options_volume_oi vo ON i.date = vo.date AND i.contract_code = vo.contract_code
LEFT JOIN stats.options_aggregate a ON i.date = a.date AND i.contract_code = a.contract_code;

COMMENT ON VIEW stats.v_options_quote IS 'Reconstructed options_quote view: JOIN of options_identity + all options sub-tables.';

-- ----------------------------------------------------------------------------
-- View: v_index_daily
--   Reconstructs daily index data via JOIN on (date, code)
--   DROP first (see v_etf_margin note re: column insertion).
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS stats.v_index_daily;
CREATE OR REPLACE VIEW stats.v_index_daily AS
SELECT
    i.date,
    i.code,
    i.name,
    -- Basic OHLCV
    bs.open,
    bs.high,
    bs.low,
    bs.close,
    bs.trading_shares,
    bs.trading_amount,
    bs.change,
    bs.change_pct,
    bs.is_ohl_estimated,
    bs.has_intraday_5mins,
    -- Valuation
    v.pe,
    v.cons_number,
    -- Technical
    t.ma5,
    t.ma5_ratio,
    t.ma20,
    t.ma60,
    t.ma120,
    t.ma252,
    t.ema6,
    t.ema9,
    t.ema12,
    t.ema20,
    t.ema26,
    t.ema60,
    t.ema120,
    t.ema252,
    t.macd_line,
    t.macd_signal,
    t.macd_hist,
    t.trading_amt_per_pct_change
FROM stats.index_identity i
LEFT JOIN stats.index_basic_stats bs ON i.date = bs.date AND i.code = bs.code
LEFT JOIN stats.index_valuation v ON i.date = v.date AND i.code = v.code
LEFT JOIN stats.index_tech_stats t ON i.date = t.date AND i.code = t.code;

COMMENT ON VIEW stats.v_index_daily IS 'Reconstructed index daily view: JOIN of index_identity + all index sub-tables.';

-- ----------------------------------------------------------------------------
-- View: v_stock_daily
--   Reconstructs stock daily data via JOIN on (date, code)
--   Mirrors v_etf_margin structure (identity + basic_stats + tech_stats +
--   liquidity_margin). DROP first (see v_etf_margin note re: column insertion).
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS stats.v_stock_daily;
CREATE OR REPLACE VIEW stats.v_stock_daily AS
SELECT
    i.date,
    i.code,
    i.name,
    -- OHLC + pct_change (mirrors etf_basic_stats)
    b.prev_close,
    b.open,
    b.high,
    b.low,
    b.close,
    b.pct_change,
    b.is_ohl_estimated,
    b.has_intraday_5mins,
    -- Stock-specific valuation
    b.pe,
    b.eps,
    b.is_pe_estimated,
    -- Technical (mirrors etf_tech_stats)
    t.ma5,
    t.ma5_ratio,
    t.ma20,
    t.ma60,
    t.ma120,
    t.ma252,
    t.ema6,
    t.ema9,
    t.ema12,
    t.ema20,
    t.ema26,
    t.ema60,
    t.ema120,
    t.ema252,
    t.macd_line,
    t.macd_signal,
    t.macd_hist,
    t.trading_amt_per_pct_change,
    -- Liquidity & margin (mirrors etf_liquidity_margin)
    lm.trading_shares,
    lm.trading_amount,
    lm.rz_buy,
    lm.rz_balance,
    lm.rq_sell_qty,
    lm.rq_balance_qty,
    lm.rq_balance_amt,
    lm.total_balance
FROM stats.stock_identity i
LEFT JOIN stats.stock_basic_stats b ON i.date = b.date AND i.code = b.code
LEFT JOIN stats.stock_tech_stats t ON i.date = t.date AND i.code = t.code
LEFT JOIN stats.stock_liquidity_margin lm ON i.date = lm.date AND i.code = lm.code;

COMMENT ON VIEW stats.v_stock_daily IS 'Reconstructed stock daily view: JOIN of stock_identity + stock_basic_stats + stock_tech_stats + stock_liquidity_margin. Mirrors v_etf_margin structure.';

-- ----------------------------------------------------------------------------
-- View: v_futures_daily
--   Reconstructs the futures daily view via JOIN on (date, code)
--   DROP first (see v_etf_margin note re: column insertion).
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS stats.v_futures_daily;
CREATE OR REPLACE VIEW stats.v_futures_daily AS
SELECT
    i.date,
    i.code,
    i.product_code,
    i.contract_month,
    i.contract_year_month,
    i.contract_type,
    i.name,
    -- Underlying mapping
    i.underlying_code,
    i.underlying_name,
    i.days_to_expiry,
    -- Basic stats
    b.open,
    b.high,
    b.low,
    b.close,
    b.settlement_price,
    b.prev_settlement,
    b.change,
    b.change_pct,
    b.trading_shares,
    b.trading_amount,
    b.open_interest,
    b.open_interest_change,
    b.delta
FROM stats.futures_identity i
LEFT JOIN stats.futures_basic_stats b ON i.date = b.date AND i.code = b.code;

COMMENT ON VIEW stats.v_futures_daily IS 'Reconstructed futures daily view: JOIN of futures_identity + futures_basic_stats. Includes underlying_code/underlying_name for cross-asset mapping (e.g. IF→000300 for CSI300).';

-- ----------------------------------------------------------------------------
-- View: v_macro_daily
--   Reconstructs the macro daily view via JOIN on (date, code)
--   DROP first (see v_etf_margin note re: column insertion).
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS stats.v_macro_daily;
CREATE OR REPLACE VIEW stats.v_macro_daily AS
SELECT
    i.date,
    i.code,
    i.name,
    i.macro_type,
    i.asset_class,
    i.unit,
    i.source,
    -- Basic stats
    b.open,
    b.high,
    b.low,
    b.close,
    b.change,
    b.change_pct,
    b.volume
FROM stats.macro_identity i
LEFT JOIN stats.macro_basic_stats b ON i.date = b.date AND i.code = b.code;

COMMENT ON VIEW stats.v_macro_daily IS 'Reconstructed macro daily view: JOIN of macro_identity + macro_basic_stats (macro daily series by asset class — precious metals: SGE Au99.99/Ag99.99, COMEX GC/SI; energy: NYMEX NG/CL; crypto: Binance BTC/ETH).';

-- ----------------------------------------------------------------------------
-- View: v_us_treasury_daily
--   Reconstructs the US macro family's date-grain face via JOIN on date:
--   one row per US business day (identity) + the US Treasury curve and
--   its market-standard term spreads. The (code, date)-grained equity
--   face stays OUTSIDE this view — read stats.us_index directly (the
--   stats.debt_credit_curve precedent: a satellite with its own grain
--   is queried by its own sql_views template).
--   DROP first (see v_etf_margin note re: column insertion).
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS stats.v_us_treasury_daily;
CREATE OR REPLACE VIEW stats.v_us_treasury_daily AS
SELECT
    i.date,
    -- US Treasury curve
    t.us_1m,
    t.us_2m,
    t.us_3m,
    t.us_4m,
    t.us_6m,
    t.us_1y,
    t.us_2y,
    t.us_3y,
    t.us_5y,
    t.us_7y,
    t.us_10y,
    t.us_20y,
    t.us_30y,
    -- market-standard term spreads
    t.term_spread_2s10s,
    t.term_spread_3m10s
FROM stats.us_macro_identity i
LEFT JOIN stats.us_treasury t ON i.date = t.date;

COMMENT ON VIEW stats.v_us_treasury_daily IS 'Reconstructed US macro daily view (date-grain face): JOIN of us_macro_identity + us_treasury (US Treasury par yield curve 1m..30y + 2s10s/3m10s term spreads, all %). US business days; equity-index bars live in stats.us_index by (code, date).';

-- ----------------------------------------------------------------------------
-- View: v_us_short_rate_daily
--   The US overnight-rates face of the family, same JOIN-on-date shape as
--   v_us_treasury_daily: one row per US business day (identity) + SOFR
--   (rate, percentiles, volume) + the IORB administered rate + the derived
--   SOFR−IORB spread. IORB is a policy STEP — rows persist its value across
--   the days an FOMC decision leaves it unchanged; NULL before 2021-07-29.
--   DROP first (see v_etf_margin note re: column insertion).
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS stats.v_us_short_rate_daily;
CREATE OR REPLACE VIEW stats.v_us_short_rate_daily AS
SELECT
    i.date,
    -- SOFR (market overnight) + its percentiles / volume
    r.sofr,
    r.sofr_p1,
    r.sofr_p25,
    r.sofr_p75,
    r.sofr_p99,
    r.sofr_volume_bn,
    -- IORB (Fed administered policy rate)
    r.iorb,
    -- derived in builds.us_macro
    r.sofr_iorb_spread
FROM stats.us_macro_identity i
LEFT JOIN stats.us_short_rate r ON i.date = r.date;

COMMENT ON VIEW stats.v_us_short_rate_daily IS 'Reconstructed US overnight-rates view (date-grain face): JOIN of us_macro_identity + us_short_rate (SOFR + percentiles + USD-bn volume, IORB administered rate, SOFR−IORB spread; rates %). US business days; IORB is a policy step, NULL before 2021-07-29.';

-- ----------------------------------------------------------------------------
-- View: v_pboc_monthly
--   The PBoC monthly statistics family's date-grain face via LEFT JOIN on
--   date: one row per calendar MONTH-END (stats.pboc_monthly_identity) +
--   the five statistics satellites — AFRE flow (元), AFRE stock
--   (元 + % growth), official reserve assets (亿美元 / 亿SDR / 万盎司),
--   the depository corporations survey (money & credit, 元, + the derived
--   money growth and the comparable-caliber M1 appendix) and overseas RMB
--   asset holdings (元). A satellite column is NULL on a month-end that
--   table does not carry (the overseas table lags the others) or that the
--   source does not publish for that month.
--   DROP first (see v_etf_margin note re: column insertion).
-- ----------------------------------------------------------------------------
DROP VIEW IF EXISTS stats.v_pboc_monthly;
CREATE OR REPLACE VIEW stats.v_pboc_monthly AS
SELECT
    i.date,
    -- AFRE flow / increment (元)
    f.afre_flow,
    f.afre_rmb_loans,
    f.afre_fx_loans,
    f.afre_entrusted_loans,
    f.afre_trust_loans,
    f.afre_undiscounted_ba,
    f.afre_corporate_bonds,
    f.afre_government_bonds,
    f.afre_equity_financing,
    f.afre_abs,
    f.afre_loans_written_off,
    -- AFRE stock (元) + published YoY growth (%)
    s.afre_stock,
    s.afre_stock_growth_pct,
    s.afre_rmb_loans_stock,
    s.afre_rmb_loans_growth_pct,
    s.afre_fx_loans_stock,
    s.afre_fx_loans_growth_pct,
    s.afre_entrusted_loans_stock,
    s.afre_entrusted_loans_growth_pct,
    s.afre_trust_loans_stock,
    s.afre_trust_loans_growth_pct,
    s.afre_undiscounted_ba_stock,
    s.afre_undiscounted_ba_growth_pct,
    s.afre_corporate_bonds_stock,
    s.afre_corporate_bonds_growth_pct,
    s.afre_government_bonds_stock,
    s.afre_government_bonds_growth_pct,
    s.afre_equity_financing_stock,
    s.afre_equity_financing_growth_pct,
    s.afre_abs_stock,
    s.afre_abs_growth_pct,
    s.afre_loans_written_off_stock,
    s.afre_loans_written_off_growth_pct,
    -- official reserve assets (亿美元 / 亿SDR / 万盎司)
    r.reserve_fx,
    r.reserve_fx_sdr,
    r.reserve_imf_position,
    r.reserve_imf_position_sdr,
    r.reserve_sdr_holdings,
    r.reserve_sdr_holdings_sdr,
    r.reserve_gold,
    r.reserve_gold_sdr,
    r.reserve_gold_10k_oz,
    r.reserve_other,
    r.reserve_other_sdr,
    r.reserve_total,
    r.reserve_total_sdr,
    -- depository corporations survey (元, % growth)
    d.net_foreign_assets,
    d.domestic_credit,
    d.claims_on_government,
    d.claims_on_nonfin_sectors,
    d.claims_on_other_fin_sectors,
    d.m2,
    d.m1,
    d.m0,
    d.corporate_demand_deposits,
    d.demand_deposits,
    d.payment_provisions,
    d.quasi_money,
    d.corporate_time_deposits,
    d.time_deposits,
    d.personal_deposits,
    d.other_deposits,
    d.deposits_excluded_m2,
    d.bonds,
    d.paid_in_capital,
    d.other_items_net,
    -- derived in builds.pboc_stats
    d.m0_yoy_pct,
    d.m1_yoy_pct,
    d.m2_yoy_pct,
    -- the PBoC's comparable-caliber M1 appendix
    d.m1_comparable_balance,
    d.m1_comparable_yoy_pct,
    -- overseas RMB asset holdings (元)
    o.overseas_equities,
    o.overseas_bonds,
    o.overseas_loans,
    o.overseas_deposits,
    o.overseas_total
FROM stats.pboc_monthly_identity i
LEFT JOIN stats.pboc_afre_flow f ON i.date = f.date
LEFT JOIN stats.pboc_afre_stock s ON i.date = s.date
LEFT JOIN stats.pboc_official_reserve r ON i.date = r.date
LEFT JOIN stats.pboc_depository_corp_survey d ON i.date = d.date
LEFT JOIN stats.pboc_overseas_rmb_assets o ON i.date = o.date;

COMMENT ON VIEW stats.v_pboc_monthly IS 'Reconstructed PBoC monthly statistics view (month-end grain face): pboc_monthly_identity LEFT JOIN the five satellites — AFRE flow (元), AFRE stock (元 + published YoY %), official reserve assets (亿美元 / 亿SDR / 万盎司), the depository corporations survey (money & credit in 元 + the derived M0/M1/M2 YoY % + the comparable-caliber M1 appendix) and overseas RMB asset holdings (元). One row per calendar month-end from 2020-01; a satellite''s columns are NULL where that table has no row for the month.';


-- ============================================================================
--  Sample queries (mirror what data_viz services return)
--  Using reconstructed views for backward compatibility
-- ============================================================================

-- (A) Debt daily: filter by date range, sorted ascending
-- SELECT date, omo_rate, omo_quantity, repo_cumulative,
--        outright_repo_marker, mlf_marker,
--        shibor_o_n, shibor_1y,
--        cb_1y, cb_10y, cb_30y
--   FROM stats.v_debt_daily
--  WHERE date >= :start_date AND date <= :end_date
--  ORDER BY date ASC;

-- (B) ETF margin: time-series for one ETF
-- SELECT date, open, high, low, close, adj_close,
--        trading_shares, trading_amount,
--        rz_balance, rq_balance_amt, total_balance
--   FROM stats.v_etf_margin
--  WHERE code = :code
--    AND date >= :start_date AND date <= :end_date
--  ORDER BY date ASC;

-- (C) Latest top-5 holdings for one ETF
-- SELECT t.rank, t.stock_code, t.stock_name, t.weight_pct
--   FROM stats.sec_composition t
--  WHERE t.code = :code
--    AND t.source_type = 'etf'
--    AND t.rank <= 5
--    AND t.snapshot_date = (
--        SELECT MAX(snapshot_date)
--          FROM stats.sec_composition
--         WHERE code = :code
--           AND source_type = 'etf'
--    )
--  ORDER BY t.rank ASC;

-- (D) Options: all contracts for one underlying within a date range
-- SELECT date, contract_code, contract_name, option_type,
--        expiry_date, days_to_expiry, strike_price, settle,
--        underlying_close, moneyness_ratio,
--        open_interest, volume,
--        implied_vol, delta, theta, gamma, vega, rho
--   FROM stats.v_options_quote
--  WHERE underlying_code = :underlying_code
--    AND date >= :start_date AND date <= :end_date
--  ORDER BY date ASC;

-- (E) Option snapshot for one (underlying, date)
-- SELECT *
--   FROM stats.v_options_quote
--  WHERE underlying_code = :underlying_code
--    AND date = :snapshot_date
--  ORDER BY expiry_date, strike_price, option_type;