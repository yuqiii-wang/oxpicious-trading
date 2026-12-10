-- ============================================================================
--  Portfolio Classification — strategy.portfolio_classification
--  The Portfolio tab's classification scope: ONE row per (mode, sec_type,
--  code) naming the 4-category bucket a security belongs to, plus the
--  metric basis that drove the decision.
--
--  Categories (static.label_dim domain 'portfolio_category'):
--    0 debt_treasury    — ChinaBond treasury: cgb_* curve codes
--                         (static.debt_classification sector RATES) and
--                         treasury bond ETFs (sec_classification industry
--                         DEBT_TREASURY)
--    1 debt_credit      — ChinaBond credit curves (mtn/lgbv/t2/ncd —
--                         sector CREDIT) and the other bond ETFs
--                         (DEBT_CORP/CONVERTIBLE/LOCAL/POLICY/GENERAL)
--    2 equity_defensive — low volatility + low PE (the defensive score rule
--                         in strategy/portfolio; banks / utilities / 红利 /
--                         benchmark broad indices)
--    3 equity_high_vol  — every other equity (exhaustive default; missing
--                         vol or a score below the threshold)
--
--  mode (domain 'portfolio_mode'): 0 singleton (the singleton strategy's
--  universe — the only mode written today), 1 pairs / 2 multi reserved.
--
--  Sector / industry are NOT stored here — the read side joins
--  stats.sec_classification (the same classification the strategy nav
--  serves) so the tree is never duplicated. Rows exist for the classified
--  universe only: all indices + ETFs + important stocks + debt curves;
--  an unclassifiable security simply has no row.
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Schema + grants (mirrors algo_configs.sql; idempotent so this file can
--  run standalone).
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The Portfolio tab's 4-bucket classification of every security — treasury and credit debt, defensive and high-volatility equity — with the volatility and PE basis that drove each decision.
-- tags: portfolio classification, 组合分类, treasury, 国债, credit, 信用债, defensive, 低波低估值, high volatility, 高波动, category, 类别, reference, 参考

CREATE SCHEMA IF NOT EXISTS strategy;

GRANT USAGE ON SCHEMA strategy TO public;
GRANT USAGE ON SCHEMA strategy TO anon;
GRANT USAGE ON SCHEMA strategy TO authenticated;
GRANT USAGE ON SCHEMA strategy TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON TABLES TO public;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON SEQUENCES TO public;

ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT SELECT ON TABLES TO anon;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON TABLES TO service_role;

ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT USAGE, SELECT ON SEQUENCES TO anon;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT USAGE, SELECT ON SEQUENCES TO authenticated;
ALTER DEFAULT PRIVILEGES IN SCHEMA strategy GRANT ALL ON SEQUENCES TO service_role;

GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA strategy TO postgres;
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA strategy TO postgres;

-- ----------------------------------------------------------------------------
--  Table: strategy.portfolio_classification
--    Written by strategy.portfolio (PortfolioClassifier) on every singleton
--    run and by `python -m strategy.portfolio` standalone. Small registry
--    table — NOT hash-partitioned.
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS strategy.portfolio_classification (
    mode            SMALLINT      NOT NULL DEFAULT 0,
    sec_type        TEXT          NOT NULL DEFAULT 'index'
        CHECK (sec_type IN ('index', 'etf', 'stock', 'debt')),
    code            TEXT          NOT NULL,
    category        SMALLINT      NOT NULL,

    -- Metric basis (as-of the classification date). Equity rows carry the
    -- annualized volatility (%) and the latest PE, both with their
    -- cross-sectional percentile WITHIN the sec_type's classified universe;
    -- the defensive score = 0.5*(1-vol_pctile) + 0.5*(1-coalesce(pe_pctile,0.5)).
    -- Debt rows are classification-driven and leave the metrics NULL.
    vol_ann         NUMERIC(10,4),
    vol_pctile      NUMERIC(6,4),
    pe              NUMERIC(12,4),
    pe_pctile       NUMERIC(6,4),
    div_yield       NUMERIC(10,6),

    classified_date DATE          NOT NULL,
    updated_at      TIMESTAMPTZ   NOT NULL DEFAULT now(),

    CONSTRAINT pk_portfolio_classification PRIMARY KEY (mode, sec_type, code),
    -- Percentiles are shares in [0,1].
    CONSTRAINT chk_portfolio_class_pctiles CHECK (
        (vol_pctile IS NULL OR (vol_pctile >= 0 AND vol_pctile <= 1)) AND
        (pe_pctile IS NULL OR (pe_pctile >= 0 AND pe_pctile <= 1))
    )
);

COMMENT ON TABLE  strategy.portfolio_classification IS
    'The Portfolio tab''s 4-bucket classification (treasury / credit debt, defensive / high-vol equity) per (mode, sec_type, code), with the vol + PE metric basis. Written by strategy.portfolio on every singleton run.';
COMMENT ON COLUMN strategy.portfolio_classification.mode IS
    'Portfolio mode (static.label_dim ''portfolio_mode''): 0 singleton — the singleton strategy''s universe; 1 pairs / 2 multi reserved for future portfolio surfaces.';
COMMENT ON COLUMN strategy.portfolio_classification.sec_type IS
    'Security universe: index / etf / stock / debt (mirrors strategy_identity.sec_type). Codes match that table: index + etf bare, stock suffixed, debt curve_<tenor>.';
COMMENT ON COLUMN strategy.portfolio_classification.code IS
    'Security code — index/etf bare 6-digit, stock WITH exchange suffix (000001.SZ), debt <curve>_<tenor> (cgb_10y).';
COMMENT ON COLUMN strategy.portfolio_classification.category IS
    'Portfolio category (static.label_dim ''portfolio_category''): 0 debt_treasury (cgb curves + DEBT_TREASURY bond ETFs), 1 debt_credit (mtn/lgbv/t2/ncd curves + other DEBT_* bond ETFs), 2 equity_defensive (score >= threshold), 3 equity_high_vol (default).';
COMMENT ON COLUMN strategy.portfolio_classification.vol_ann IS
    'Annualized close-to-close volatility in % (the analysis.volatility hv formula: trailing-252-row std ddof=1 of daily log returns x sqrt(252) x 100; min 60 rows). NULL when the security lacks enough closes.';
COMMENT ON COLUMN strategy.portfolio_classification.vol_pctile IS
    'Cross-sectional percentile of vol_ann WITHIN the sec_type''s classified universe ([0,1]).';
COMMENT ON COLUMN strategy.portfolio_classification.pe IS
    'Latest PE (analysis.pe_codes.latest_pe at the classification date). NULL when the security publishes none.';
COMMENT ON COLUMN strategy.portfolio_classification.pe_pctile IS
    'Cross-sectional percentile of pe WITHIN the sec_type''s classified universe ([0,1]); NULL counted as 0.5 by the score rule.';
COMMENT ON COLUMN strategy.portfolio_classification.div_yield IS
    'Latest dividend yield (fraction; analysis.pe_codes.latest_dividend_yield) — informational, does not drive the bucket.';
COMMENT ON COLUMN strategy.portfolio_classification.classified_date IS
    'The date the classification was computed (wall clock at the sync).';
COMMENT ON COLUMN strategy.portfolio_classification.updated_at IS
    'Row upsert timestamp (UTC).';
