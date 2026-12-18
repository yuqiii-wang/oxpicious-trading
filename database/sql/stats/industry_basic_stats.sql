-- ============================================================================
--  Industry Basic Stats — cross-sectional aggregation of
--  REBASED-TO-100 index OHLC across member indices within each industry,
--  bucketed by pool_size. Renamed from analysis.industry_sentiments
--  (2026-08-24) and promoted to a STATS table, mirroring
--  index_basic_stats.sql / stock_basic_stats.sql conventions.
--
--  Table: stats.industry_basic_stats
--    PK: (industry_id, date, pool_size, aggregation_src)
--    pool_size ∈ ('small','mid','large','all')
--      small = stock_num < 51    (tight thematic indices, e.g. 中证银行 50)
--      mid   = stock_num 51-180  (mid-cap baskets, e.g. CSI 100/200)
--      large = stock_num > 180   (broad baskets, e.g. CSI 300/500/800/1000)
--      all   = every member index regardless of pool size
--    aggregation_src ∈ ('index','etf','stock','all') — which member universe
--      the row aggregates (static.label_dim 'aggregation_src' codes):
--      0 index = member indices (reserved; not populated yet),
--      1 etf   = the industry's member ETFs (two-hop membership: ETF →
--                sec_classification.parent_index_code → the parent index's
--                industry + pool_size class),
--      2 stock = the UNION of stocks composing the member indices,
--      3 all   = the blended aggregate (the former single row — every
--                existing consumer reads THIS row; it must be pinned via
--                aggregation_src = 3 in every direct SELECT).
--    One row per (date, industry_id, pool_size) slice stores the MEAN of the
--    rebased-to-100 OHLC values (the COMPOSITE index OHLC) across member
--    indices in that slice on that date. Since 2026-12-18 the margin step
--    also writes per-source rows: the aggregation_src = 3 row carries the
--    composite OHLC/PE/index_count AND the combined stock+ETF turnover;
--    the aggregation_src = 1 (etf) / 2 (stock) rows carry ONLY
--    total_trading_amount of their own member universe (OHLC/PE/index_count
--    NULL — they are index-space aggregates, not yet split per source).
--
--  REBASE CONVENTION (fixed at history start, scale-invariant)
--    Each member index is scaled by ONE per-index factor = 100 / first
--    available close (per-index first date — indices listed later start at
--    100 on their own first date). The SAME factor is applied to open /
--    high / low / close so the composite OHLC preserves each member's
--    intraday shape on a common close-anchored scale:
--      rebased_open  = open  × (100 / first_close)
--      rebased_high  = high  × (100 / first_close)
--      rebased_low   = low   × (100 / first_close)
--      rebased_close = close × (100 / first_close)
--    mean_open / mean_high / mean_low / mean_close are the cross-sectional
--    MEANs of these rebased values across member indices in the slice —
--    together they form the composite index OHLC. mean_close is the former
--    mean_price column (same rebased-to-100 close logic, rehooked).
--    Rows with NULL open/high/low (e.g. estimated-close rows) are excluded
--    from that field's mean only (pandas skipna semantics) — they still
--    contribute to mean_close / var_price.
--
--    mean_pe and total_trading_amount are computed on RAW values (no rebasing):
--      • PE is already a ratio (scale-invariant) — rebasing would lose the
--        absolute valuation level (you want to see 15x vs 30x, not 100 vs 200).
--        mean_pe = AVG(raw PE) across member indices, NULL PE excluded.
--      • total_trading_amount = SUM(trading_amount) across the UNION of
--        member securities' compositions, per aggregation_src: stock (2)
--        sums stats.stock_liquidity_margin.trading_amount over the union of
--        stocks from all member indices' active compositions; etf (1) sums
--        stats.etf_liquidity_margin.trading_amount over the industry's
--        member ETFs; all (3) sums stock + etf COMBINED (the Margin Trends
--        "All (SUM stock+ETF)" semantics). This captures total industry
--        capital flow (yuan), counting each security ONCE even if it
--        appears in multiple member indices. trading_amount sources are in
--        yuan (converted from source CSV 成交金额(万元) × 10000).
--
--    NOTE: the rebased-to-100 ANCHOR for the mean_* columns is the START OF
--    ALL HISTORY (fixed server-side). The frontend multi-line plot uses a
--    CLIENT-SIDE slider that re-rebases the LINES to the slider's window-start
--    — so the mean/var overlay and the lines are aligned only when the slider
--    is at full range. When the slider narrows, the lines re-rebase but the
--    mean/var overlay stays anchored at history start. This tradeoff was
--    chosen by the user: server-side precompute is cleanest with a single
--    fixed anchor.
--
--    LATEST-SNAPSHOT-ONLY (no temporal filter): stock_num and the stock
--    union for total_trading_amount are looked up from the LATEST
--    sec_composition snapshot per index code, regardless of the row's date.
--    This is a temporal extrapolation — the current composition is used as
--    a proxy for historical membership. Rationale: sec_composition only has
--    a few recent snapshots (from 2026-06-30 onward); filtering on
--    snapshot_date <= date would drop ALL pre-snapshot dates, leaving
--    non-all pool_size slices and total_trading_amount with only ~24 days
--    of history. Using the latest snapshot gives full history. The trading
--    VALUES (OHLC, PE, trading_amount) are all historical — only the
--    stock UNIVERSE and pool_size classification use the latest snapshot.
--
--  BROAD-MARKET INDICES
--    Broad-market benchmarks (CSI 300, SSE 50, etc.) are classified in
--    stats.sec_classification under industry_ids BROAD_CSI, BROAD_SSE,
--    BROAD_SZSE, BROAD_STAR — they appear as 'industries' in the themes tree
--    and are aggregated IDENTICALLY to industry indices (no special handling).
--    The 'all' pool_size slice for BROAD_* industries gives the broad-market
--    aggregate.
--
--  SOURCE
--    stats.index_basic_stats.open/high/low/close  (raw daily index OHLC)
--    stats.index_valuation.pe                     (raw daily PE ratio)
--    JOIN stats.sec_classification  (type='index') for industry membership
--    JOIN stats.sec_classification  (type='etf' → parent_index_code) for the
--                                   ETF member universe of aggregation_src=1
--    stats.sec_composition          (stock_num → pool_size classification;
--                                    the stock union of aggregation_src=2)
--    stats.stock_liquidity_margin.trading_amount  (stock turnover, src 2+3)
--    stats.etf_liquidity_margin.trading_amount    (ETF turnover, src 1+3)
--
--  COMPOSITION-ONLY FILTER
--    Only indices that have at least one snapshot in stats.sec_composition
--    (source_type='index') are included. Indices WITHOUT any composition
--    data are dropped entirely — they contribute nothing to any pool_size
--    slice. pool_size classification is only meaningful for indices whose
--    member count is known, and the 'all' slice reflects compositioned
--    indices only.
--
--  DUMMY-INDEX FILTER
--    Synthetic DUMMY_* indices (stats.sec_classification.is_dummy = TRUE —
--    placeholder parents for orphan ETFs) are SKIPPED when empty, i.e. when
--    they carry no stats.index_basic_stats rows. They never do (they are
--    regenerated each classification build with no OHLC data), so in
--    practice all dummy indices are excluded; the guard keeps the intent
--    explicit should a dummy ever gain data.
--
--  POPULATION
--    builds.industry (python -m builds.industry) — incremental (missing
--    dates only, source stats.index_identity) or --force
--    (truncate-then-recompute). Rebase point is per-index first-available
--    close (history start). Per (date, industry_id, pool_size), aggregates
--    across member indices in that slice: mean_open/high/low/close (on
--    rebased-to-100 OHLC), var_price (on rebased-to-100 close — kept from
--    the former schema, cross-index dispersion), mean_pe (on raw PE),
--    total_trading_amount. index_count = number of member indices
--    with close data contributing on that date (PE means may be computed
--    over fewer indices when some lack valuation data). Since 2026-12-18
--    the margin step writes THREE rows per (date, industry_id, pool_size):
--    aggregation_src = 3 (all — composite aggregates + combined stock+ETF
--    turnover), 2 (stock — stock-union turnover from
--    stock_liquidity_margin) and 1 (etf — member-ETF turnover from
--    etf_liquidity_margin); the per-source rows carry ONLY
--    total_trading_amount (+ keys + industry_label). Every existing
--    consumer of the composite/OHLC columns reads aggregation_src = 3.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each composite industry's daily cross-section — member-index OHLC rebased to a common scale, mean PE, variance and total member turnover per aggregation source (stock / etf / all), per pool size.
-- tags: industry, 行业, composite index, 行业指数, ohlcv, K线, pe, 市盈率, trading amount, 成交额, margin, 融资融券, aggregation source


CREATE TABLE IF NOT EXISTS stats.industry_basic_stats (
    date                      DATE          NOT NULL,
    industry_id               TEXT          NOT NULL,
    pool_size                 SMALLINT      NOT NULL,  -- label code (static.label_dim 'pool_size'): 0=small 1=mid 2=large 3=all
    aggregation_src           SMALLINT      NOT NULL DEFAULT 3,  -- label code (static.label_dim 'aggregation_src'): 0=index 1=etf 2=stock 3=all

    -- Display label (denormalized)
    industry_label            TEXT          NOT NULL DEFAULT '',

    -- Number of member indices contributing to this (date, industry_id, pool_size) slice.
    index_count               INTEGER,

    -- Composite index OHLC: cross-sectional MEAN of rebased-to-100 OHLC
    -- values across member indices in this slice on this date. All four
    -- fields share the per-index scale factor 100 / first available close.
    -- 100 = members flat vs history start.
    mean_open                 NUMERIC(12,6),
    mean_high                 NUMERIC(12,6),
    mean_low                  NUMERIC(12,6),
    mean_close                NUMERIC(12,6),

    -- Cross-sectional VARIANCE of rebased-to-100 close values across member
    -- indices in this slice on this date. Captures cross-index dispersion
    -- (how spread out the member indices are on this date). Kept from the
    -- former industry_sentiments schema (non-mean_* logic unchanged).
    var_price                 NUMERIC(20,6),

    -- Cross-sectional MEAN of raw PE (stats.index_valuation.pe) across member
    -- indices in this slice on this date. NULL PE values excluded. NULL when
    -- no member indices have PE data on this date.
    mean_pe                   NUMERIC(12,6),

    -- Total trading_amount (yuan) for THIS row's aggregation_src universe:
    -- src 3 (all) = stock + ETF combined, src 2 (stock) = SUM of
    -- stats.stock_liquidity_margin.trading_amount across the UNION of stocks
    -- from all member indices' active compositions, src 1 (etf) = SUM of
    -- stats.etf_liquidity_margin.trading_amount over the member ETFs. Each
    -- security counted ONCE (union, not sum-per-index). NULL when no
    -- trading_amount data is available for the union set on this date.
    total_trading_amount      NUMERIC(24,4),

    -- Intraday net-move liquidity ratio: total_trading_amount /
    -- (mean_close - mean_open), signed (negative on down days).
    -- NULL when inputs are missing or |value| overflows NUMERIC(18,6).
    trading_amt_per_pct_change NUMERIC(18,6),

    CONSTRAINT pk_industry_basic_stats PRIMARY KEY (industry_id, date, pool_size, aggregation_src),
    CONSTRAINT chk_industry_basic_stats_pool
        CHECK (pool_size BETWEEN 0 AND 3),
    CONSTRAINT chk_industry_basic_stats_agg_src
        CHECK (aggregation_src BETWEEN 0 AND 3)
) PARTITION BY HASH (industry_id);

-- Native hash partitions (8) keyed by industry_id
-- Native hash partitions (8) keyed by code — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p07
SELECT public.create_hash_partitions('stats', 'industry_basic_stats', 8);

-- Indexes for the common access patterns:
--   1. Per-industry + pool_size time series (drives the chart on the
--      MarketBeta page).
--   2. Per-date snapshot (drives the latest-date industries list).
CREATE INDEX IF NOT EXISTS idx_industry_basic_stats_industry_pool_date
    ON stats.industry_basic_stats (industry_id, pool_size, date);
CREATE INDEX IF NOT EXISTS idx_industry_basic_stats_date_industry
    ON stats.industry_basic_stats (date, industry_id);

COMMENT ON TABLE  stats.industry_basic_stats                IS 'Industry daily cross-section: one row per (industry_id, date, pool_size, aggregation_src). Aggregates index OHLC across member indices (stats.sec_classification type=''index'' AND industry_id matches AND index has composition data in stats.sec_composition source_type=''index'') in the named pool_size slice. Indices WITHOUT composition data are excluded entirely; synthetic DUMMY_* indices are skipped when empty. mean_open/high/low/close: composite index OHLC = cross-sectional mean of rebased-to-100 OHLC, single per-index scale factor 100 / first available close applied to all four fields (mean_close is the former mean_price) — carried by the aggregation_src = 3 (all) row only. var_price: VARIANCE of rebased-to-100 close. mean_pe: raw PE from stats.index_valuation. total_trading_amount: SUM of trading_amount per aggregation_src universe — stock (2) from stock_liquidity_margin over the member-stock union, etf (1) from etf_liquidity_margin over the member ETFs, all (3) stock+ETF combined (yuan). pool_size: small (stock_num<51), mid (51-180), large (>180), all (every compositioned member). Broad-market industries BROAD_CSI/BROAD_SSE/BROAD_SZSE/BROAD_STAR are aggregated identically. Built by builds.industry (incremental / --force truncate-then-recompute). Composite-column consumers MUST pin aggregation_src = 3.';
COMMENT ON COLUMN stats.industry_basic_stats.pool_size      IS 'Pool-size slice as its static.label_dim (''pool_size'' domain) SMALLINT code: 0 small (stock_num<51), 1 mid (51-180), 2 large (>180), 3 all (every member). Code order is semantic (small -> all); API listings order via label_dim.sort_order (the pre-refactor alphabetical presentation). Classification source: stats.sec_composition (LATEST snapshot per code, no temporal filter — same composition used for all dates).';
COMMENT ON COLUMN stats.industry_basic_stats.aggregation_src IS 'Aggregation-source universe as its static.label_dim (''aggregation_src'' domain) SMALLINT code: 0 index (member indices — reserved, not populated yet), 1 etf (the industry''s member ETFs, two-hop membership ETF -> sec_classification.parent_index_code -> parent index''s industry + pool class), 2 stock (the UNION of stocks composing the member indices), 3 all (the blended aggregate — the former single row). Code order is semantic (index -> etf -> stock -> all). The aggregation_src = 3 row carries the composite OHLC/PE/index_count AND the combined stock+ETF total_trading_amount; the 1/2 rows carry ONLY total_trading_amount of their own universe (OHLC/PE/index_count/trading_amt_per_pct_change NULL). Every composite-column consumer MUST pin aggregation_src = 3 (the PK index seeks it; unpinned joins fan rows ×3). ETF membership mirrors analysis.margin_industry_stats'' ETF side; orphan ETFs (DUMMY_* parents) are excluded. Populated by builds.industry since 2026-12-18 (Margin Trends category all/etf/stock = codes 3/1/2).';
COMMENT ON COLUMN stats.industry_basic_stats.index_count    IS 'Number of distinct member indices with close data contributing to this (date, industry_id, pool_size) slice on this date.';
COMMENT ON COLUMN stats.industry_basic_stats.mean_open      IS 'AVG(rebased_to_100 open) across member indices in this pool_size slice on this date — composite index open. All OHLC fields share the per-index scale factor 100 / first available close (history start). Rows with NULL open are excluded from this mean only.';
COMMENT ON COLUMN stats.industry_basic_stats.mean_high      IS 'AVG(rebased_to_100 high) across member indices in this pool_size slice on this date — composite index high. All OHLC fields share the per-index scale factor 100 / first available close (history start). Rows with NULL high are excluded from this mean only.';
COMMENT ON COLUMN stats.industry_basic_stats.mean_low       IS 'AVG(rebased_to_100 low) across member indices in this pool_size slice on this date — composite index low. All OHLC fields share the per-index scale factor 100 / first available close (history start). Rows with NULL low are excluded from this mean only.';
COMMENT ON COLUMN stats.industry_basic_stats.mean_close     IS 'AVG(rebased_to_100 close) across member indices in this pool_size slice on this date — composite index close (former mean_price column, same logic). Rebased-to-100 at each index''s first available close (history start). 100 = members flat vs their history-start value.';
COMMENT ON COLUMN stats.industry_basic_stats.var_price      IS 'VARIANCE(rebased_to_100 close) across member indices in this pool_size slice on this date. Captures cross-index dispersion (how spread out the members are).';
COMMENT ON COLUMN stats.industry_basic_stats.mean_pe        IS 'AVG(raw PE) across member indices in this pool_size slice on this date. Source: stats.index_valuation.pe. NULL PE values excluded from the mean; PE = 0 is treated as a no-data marker and likewise excluded (never averaged in as 0). NULL when no member indices have PE data on this date.';
COMMENT ON COLUMN stats.industry_basic_stats.total_trading_amount IS 'SUM(trading_amount) across THIS row''s aggregation_src universe (yuan): src 2 (stock) — the UNION of stocks from all member indices'' compositions (LATEST sec_composition snapshot per code, no temporal filter — same stock universe for all dates) from stats.stock_liquidity_margin; src 1 (etf) — the industry''s member ETFs from stats.etf_liquidity_margin; src 3 (all) — stock + ETF combined (the Margin Trends "All (SUM stock+ETF)" semantics). Each security counted ONCE (union, not sum-per-index). NULL when no trading_amount data is available for the universe on this date. NULL on rows where the universe has no margin-eligible members.';
COMMENT ON COLUMN stats.industry_basic_stats.trading_amt_per_pct_change IS 'Intraday net-move liquidity ratio at the composite-slice level: total_trading_amount / (mean_close - mean_open), SIGNED — positive when the composite closed above its open, negative below (the sign carries the move direction). mean_open/mean_close are the rebased-to-100 composite OHLC (same units); total_trading_amount is the slice''s union-stock turnover (yuan). Zero move (mean_close = mean_open — flat slice day): denominator floored to 1.0, so the stored value equals the raw total trading amount (mov_ave_spread zero-denominator convention — a pragmatic floor, NOT a true ratio). NULL when any input is NULL (e.g. no stock amount data) or |value| >= 1e12 (NUMERIC(18,6) bound). Computed by builds.industry.';

-- ----------------------------------------------------------------------------
--  View: stats.industry_identity — the industry entities in the SAME
--  (date, code, name) identity shape as stats.{etf,index,stock}_identity,
--  derived from the pool-'all' (3) + aggregation_src-'all' (3) slice of
--  industry_basic_stats (the composite row every computable industry
--  lands in — the pin keeps the view one-row-per (date, industry) now
--  that the margin step writes per-source rows alongside).
--
--  A VIEW, not a table: the industry universe is fully derived from
--  industry_basic_stats (built by builds.industry) — an identity TABLE
--  would duplicate it and drift. The analysis consumers read it through
--  the exact identity-table contract:
--    • active-universe pre-filter (fetch_codes_with_recent_data_async —
--      codes with a row in the last N trading days),
--    • analysis missing-date detection (find_missing_analysis_dates —
--      the UNION of identity dates forms the expected set),
--    • per-code name lookup in the analysis codes-summary refreshes
--      (analysis.mov_ave_spreads_codes / analysis.pe_codes LATERAL).
--  code = industry_id (e.g. 'BANKS'), name = industry_label (e.g. '银行').
-- ----------------------------------------------------------------------------
CREATE OR REPLACE VIEW stats.industry_identity AS
SELECT DISTINCT
       ib.date,
       ib.industry_id   AS code,
       ib.industry_label AS name
FROM stats.industry_basic_stats ib
WHERE ib.pool_size = 3
  AND ib.aggregation_src = 3;

COMMENT ON VIEW stats.industry_identity IS
    'Industry identity view: one row per (date, industry_id) of the pool-''all'' (3) + aggregation_src-''all'' (3) composite slice of stats.industry_basic_stats, reshaped to the stats.{etf,index,stock}_identity (date, code, name) contract (code = industry_id, name = industry_label). The aggregation_src pin keeps the view one-row-per (date, industry) since 2026-12-18, when the margin step began writing per-source (etf/stock) rows alongside the composite row. Derived — never INSERT directly; the population follows builds.industry. Consumed by the analysis pipelines (mov_ave_spread, pe_and_dividends) as sec_type ''industry'' (static.label_dim code 3) for the active-universe pre-filter, missing-date detection, and the codes-summary name lookup.';
