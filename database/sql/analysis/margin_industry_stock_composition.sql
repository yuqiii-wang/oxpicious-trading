-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each industry's daily margin financing aggregated over its member indices' stock compositions — the composition-union stock side, with the member-normalized curves alongside.
-- tags: margin, 融资融券, industry, 行业, financing balance, 融资余额, composition, 成分股




-- ============================================================================
--  Margin Industry Stock Composition — per-(date, industry_id) aggregation of
--  STOCK RONGZI (融资) margin flows over the industry's ASSIGNED-INDEX
--  COMPOSITIONS (the industry_basic_stats membership pattern — NOT the
--  per-stock primary-industry mapping of analysis.margin_industry_stats).
--
--  MEMBER SET (mirrors builds.industry's total_trading_amount stock union —
--  stats.industry_basic_stats aggregation_src = 2 since 2026-12-18)
--    An industry's members are the UNION of the stock compositions of its
--    ASSIGNED member indices (stats.sec_classification type='index',
--    is_active, industry_id <> '' — broad-market and strategy industries
--    included, aggregated identically) across stats.sec_composition
--    source_type='index' snapshots (DISTINCT (industry_id, stock_code) over
--    ALL snapshots — the temporal-extrapolation convention of
--    stats.industry_basic_stats: the current composition proxies historical
--    membership, so a member's FULL margin history contributes, including
--    dates before it entered the composition). A stock in several member
--    indices of the same industry is counted ONCE per industry (union, not
--    sum-per-index); a stock spanning SEVERAL industries contributes to
--    EACH of them (unlike margin_industry_stats, where a stock maps to its
--    single primary industry).
--
--    Composition members are intersected with the ACTIVE-RONGZI universe
--    (codes with rz_balance > 0 in the last 30 calendar days — the SAME
--    admission analysis.margins applies to its stock side), so
--    delisted / long-suspended members drop out of the whole series.
--
--  AGGREGATES PER (date, industry_id) — SAME semantics as the stock side of
--  analysis.margin_industry_stats:
--    stock_margin_balance / stock_margin_buy       = SUM(rz_*) over members
--    stock_margin_balance_norm / stock_margin_buy_norm
--                                                  = AVG(rz_*) over members
--      with a NON-NULL NON-ZERO value that date (zero-margin members
--      excluded from BOTH numerator and denominator)
--    Member series are INTERPOLATED before aggregation (analysis-layer
--    smoothing — the SRC stats tables stay raw; see
--    analysis.margin_industry_stats). A 0 SUM is stored as NULL — no member
--    contributed on that date, never a genuine zero-margin day.
--
--  UI: the Margin Trends 'industry' attribution's Stock category (the
--  composition-based stock curve beside the ETF category and the combined
--  SUM(stock+etf) All curve of margin_industry_stats).
--
--  Table: analysis.margin_industry_stock_composition
--    PK: (industry_id, date)
--
--  POPULATION: analysis.margins.industry_stocks
--    (python -m analysis.margins.industry_stocks — incremental
--    missing-date + trailing-rewrite window, --force truncate-then-recompute).
-- ============================================================================
DROP TABLE IF EXISTS analysis.margin_industry_stock_composition;
CREATE TABLE analysis.margin_industry_stock_composition (
    date                      DATE          NOT NULL,
    industry_id               TEXT          NOT NULL,

    -- Display label (denormalized, from stats.sec_classification)
    industry_label            TEXT          NOT NULL DEFAULT '',

    -- SUM(rz_balance) — rongzi OUTSTANDING (yuan) over composition members.
    stock_margin_balance      NUMERIC(24,4),

    -- SUM(rz_buy) — daily rongzi BUY amount (yuan, FLOW).
    stock_margin_buy          NUMERIC(24,4),

    -- AVG(rz_*) over members with a NON-NULL NON-ZERO value on this date
    -- (the per-member-normalized curve; NULL when no member contributed).
    stock_margin_balance_norm NUMERIC(24,4),
    stock_margin_buy_norm     NUMERIC(24,4),

    CONSTRAINT pk_margin_industry_stock_composition PRIMARY KEY (industry_id, date)
) PARTITION BY HASH (industry_id);

-- Native hash partitions (8) keyed by industry_id
SELECT public.create_hash_partitions('analysis', 'margin_industry_stock_composition', 8);

CREATE INDEX IF NOT EXISTS idx_margin_industry_stock_comp_date
    ON analysis.margin_industry_stock_composition (date, industry_id);

COMMENT ON TABLE  analysis.margin_industry_stock_composition IS 'Per-(industry_id, date) aggregation of STOCK RONGZI (融资) margin flows over the industry''s ASSIGNED-INDEX COMPOSITIONS (the stats.industry_basic_stats membership pattern): the members are the DISTINCT (industry_id, stock_code) union of the stock compositions (stats.sec_composition source_type=''index'', ALL snapshots — temporal extrapolation) of the industry''s member indices (stats.sec_classification type=''index'', is_active, broad/strategy industries included), intersected with the active-rongzi universe (rz_balance > 0 in the last 30 calendar days — the analysis.margins stock admission). A stock in several member indices counts ONCE per industry; a stock spanning several industries contributes to EACH. stock_margin_balance/buy = SUM(rz_*), the *_norm cols = AVG(rz_*) over members with a NON-NULL NON-ZERO value that date. MEMBER SERIES ARE INTERPOLATED BEFORE AGGREGATION (analysis-layer smoothing — the SRC stats tables stay raw: linear bridges across <= 10-row NULL/0 runs, trailing hold <= 5 rows over the T+1/T+2 publication lag), so a 0 SUM is stored as NULL only where every member is missing beyond the bounds (still = no member contributed, never a genuine zero-margin day). Incremental runs re-derive the 6 most recent source dates (trailing-rewrite window) and fetch a widened window around the targets so the bridges have anchors. Serves the Margin Trends ''industry'' attribution Stock category (beside the ETF category and the combined SUM(stock+etf) All curve of analysis.margin_industry_stats). RONGZI only. Built by analysis.margins.industry_stocks (incremental / --force truncate-then-recompute); all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.margin_industry_stock_composition.date             IS 'Trading date.';
COMMENT ON COLUMN analysis.margin_industry_stock_composition.industry_id      IS 'Industry identifier (e.g. BANKS, SEMI, BROAD_CSI). Derived from the industry_id of the member indices whose compositions supply the members (stats.sec_classification type=''index'').';
COMMENT ON COLUMN analysis.margin_industry_stock_composition.industry_label   IS 'Display label (denormalized from stats.sec_classification.industry_label).';
COMMENT ON COLUMN analysis.margin_industry_stock_composition.stock_margin_balance IS 'SUM(stats.stock_liquidity_margin.rz_balance) across the industry''s composition-union stocks on this date. Yuan. NULL = no member contributed on this date (zeros are never stored).';
COMMENT ON COLUMN analysis.margin_industry_stock_composition.stock_margin_buy     IS 'SUM(stats.stock_liquidity_margin.rz_buy) across the industry''s composition-union stocks on this date. Yuan (FLOW — daily rongzi BUY amount / 融资买入额). NULL = no member contributed on this date (zeros are never stored).';
COMMENT ON COLUMN analysis.margin_industry_stock_composition.stock_margin_balance_norm IS 'AVG(stats.stock_liquidity_margin.rz_balance) across the industry''s composition-union stocks with a NON-NULL NON-ZERO rz_balance on this date (zero-margin members excluded from BOTH numerator and denominator). Yuan per member. NULL = no member contributed on this date.';
COMMENT ON COLUMN analysis.margin_industry_stock_composition.stock_margin_buy_norm     IS 'AVG(stats.stock_liquidity_margin.rz_buy) across the industry''s composition-union stocks with a NON-NULL NON-ZERO rz_buy on this date. Yuan per member (FLOW). NULL = no member contributed on this date.';

INSERT INTO analysis.analysis_identity (name, detail_name, summary_name, last_run_datetime, description) VALUES
    ('margin_industry_stock_composition', 'margin_industry_stock_composition', NULL, NOW(),
     'Per-(date, industry_id) aggregation of STOCK RONGZI (融资) margin flows over the industry''s ASSIGNED-INDEX COMPOSITIONS (the stats.industry_basic_stats membership pattern — DISTINCT (industry_id, stock_code) union of member indices'' composition snapshots, temporal extrapolation, intersected with the active-rongzi universe): stock_margin_balance/buy SUMs plus the *_norm member AVERAGES (AVG over members with non-NULL non-zero rz_*). A stock in several member indices counts once per industry; a stock spanning several industries contributes to each (unlike margin_industry_stats'' per-stock primary-industry mapping). Member series are INTERPOLATED before aggregation (analysis-layer smoothing; the SRC stats tables stay raw). Serves the Margin Trends ''industry'' attribution Stock category. RONGZI only. Built by analysis.margins.industry_stocks (incremental + trailing-rewrite window / --force truncate-then-recompute); all INSERTs in Python.')
ON CONFLICT (name) DO UPDATE SET
    detail_name       = EXCLUDED.detail_name,
    summary_name      = EXCLUDED.summary_name,
    last_run_datetime = NOW(),
    description       = EXCLUDED.description;
