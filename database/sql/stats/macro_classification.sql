-- ============================================================================
--  Macro Classification — two-level (region/scope -> asset class) taxonomy
--  and live coverage metadata for US Macro + Global Macro + CN Macro series.
--
--  The macro counterpart of stats.sec_classification (same 8-column tree
--  shape: code, name, sector_id/sector_label, industry_id/industry_label/
--  industry_slug, is_industry_not_strategy, plus live coverage first_date/
--  last_date/n_days/is_active) without the equity-only hierarchy / venue
--  columns (no exchange, no parent_index_code, no strategy column).
--
--  Authoritative hand-editable source of record:
--    database/sec_statics/macro_classification.json
--      (viewable/editable in Config -> Security Classification, mirroring
--       the index classification static JSON pattern)
--  Built/refreshed by:
--    builds.classification (builds/classification/sector_industry/macro/)
--      — denormalizes labels from catalog and refreshes coverage from
--        stats.v_macro_series_identity (the macro universe's identity view).
--
--  Two-level classification model (industry-only, NO strategy column):
--    L1 sector   — region/scope:  US 美国宏观  |  GLOBAL 全球宏观  |
--                                 CN 中国宏观
--    L2 industry — asset class:   US_RATES 美债利率 | US_EQUITY 美股指数 |
--                                 US_FX 美元汇率 | PRECIOUS_METAL 贵金属 |
--                                 ENERGY 能源 | CRYPTO 加密货币 |
--                                 CN_POLICY_RATE 政策利率 |
--                                 CN_LIQUIDITY 流动性投放 |
--                                 CN_SOCIAL_FINANCING 社会融资 |
--                                 CN_MONEY_CREDIT 货币信贷 |
--                                 CN_OFFICIAL_RESERVE 官方储备 |
--                                 CN_FOREIGN_HOLDING 境外人民币资产
--    L3 item     — one macro series (ust / sofr / iorb / SPX / IXIC / DJI
--                  / DXY / Au99.99 / Ag99.99 / GC / SI / NG / CL / BTC / ETH
--                  / omo_rate / omo_rate_1d / mlf_rate / lpr_1y / lpr_5y /
--                  omo_quantity / omo_quantity_1d / repo_net_injection /
--                  repo_cumulative / outright_repo_quantity / mlf_quantity /
--                  the 社会融资 afre_* series / the money & credit m0 m1 m2
--                  … series / the 官方储备 reserve_* series / the
--                  overseas_* holdings series)
--  The CN branch is what the PBoC DOES and PUBLISHES — never a
--  market-traded price: the policy side (administered rates + open-market
--  operations; the 'cn macro' head-tag vocabulary of the stats.debt_* DDL
--  banners) and, since 2026-12-05, the PBoC's monthly STATISTICS (社会融资
--  规模, money & credit, official reserve assets, overseas RMB holdings —
--  the month-end stats.pboc_* tables). Every CN code is defined once in
--  stats.v_cn_macro_series (each CN code IS its source column). The market
--  side (SHIBOR, repo fixings, the ChinaBond curves, CDS) is the `debt`
--  domain, never here.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The two-level classification (US vs Global vs CN macro, by asset class) and live date coverage of every macro series across global commodities/crypto, US rates/equities/FX/overnight rates and the PBoC's administered rates, open-market operations and monthly money, credit and reserve statistics.
-- tags: macro, 宏观, us macro, 美国宏观, global macro, 全球宏观, cn macro, 中国宏观, classification, 分类, sector, 板块, asset class, 资产类别, policy rate, 政策利率, liquidity, 流动性, social financing, 社会融资, money supply, 货币供应量, official reserve assets, 官方储备, overseas holdings, 境外持有, reference, 参考

CREATE TABLE IF NOT EXISTS stats.macro_classification (
    code                      TEXT          NOT NULL,
    name                      TEXT          NOT NULL DEFAULT '',

    sector_id                 TEXT          NOT NULL,
    sector_label              TEXT          NOT NULL,
    industry_id               TEXT          NOT NULL,
    industry_label            TEXT          NOT NULL,
    industry_slug             TEXT          NOT NULL,

    -- Always TRUE: macro has no strategy column (single-column nav, like debt).
    is_industry_not_strategy  BOOLEAN       NOT NULL DEFAULT TRUE,

    -- Backing stats table as its static.label_dim ('macro_source' domain)
    -- SMALLINT code: 0 = macro_daily (stats.macro_basic_stats / macro_identity),
    -- 1 = us_index (stats.us_index), 2 = us_treasury (stats.us_treasury),
    -- 3 = us_short_rate (stats.us_short_rate), 4 = debt_omo, 5 = debt_repo,
    -- 6 = debt_outright_repo, 7 = debt_mlf, 8 = debt_lpr (the PBoC policy
    -- tables behind stats.v_cn_macro_series), 9 = pboc_afre_flow,
    -- 10 = pboc_afre_stock, 11 = pboc_official_reserve,
    -- 12 = pboc_depository_corp_survey, 13 = pboc_overseas_rmb_assets (the
    -- PBoC month-end statistics tables behind the same view).
    macro_source              SMALLINT      NOT NULL,
    unit                      TEXT          NOT NULL DEFAULT '',
    sort_order                SMALLINT      NOT NULL DEFAULT 0,

    first_date                DATE,
    last_date                 DATE,
    n_days                    INTEGER       NOT NULL DEFAULT 0,
    is_active                 BOOLEAN       NOT NULL DEFAULT TRUE,

    CONSTRAINT pk_macro_classification PRIMARY KEY (code),
    CONSTRAINT chk_macro_classification_no_strategy CHECK (is_industry_not_strategy = TRUE)
);

COMMENT ON TABLE  stats.macro_classification                          IS 'Two-level classification (L1 region/scope -> L2 asset class -> L3 series) and live coverage for US + Global + CN Macro series. Mirrors stats.sec_classification''s 8-column nav tree contract without equity-only columns or strategy dimension. Built by builds.classification from database/sec_statics/macro_classification.json; serves GET /api/macro/themes.';
COMMENT ON COLUMN stats.macro_classification.code                     IS 'Macro series code: stats.macro_identity.code (Au99.99, Ag99.99, GC, SI, NG, CL, BTC, ETH), stats.us_index.code (SPX, IXIC, DJI, DXY), ''ust'' for the US Treasury yield curve (stats.us_treasury), ''sofr'' / ''iorb'' for the US overnight rates (stats.us_short_rate), or a CN macro series — the code IS its source column of stats.v_cn_macro_series (the PBoC policy tables: omo_rate, omo_rate_1d, mlf_rate, lpr_1y, lpr_5y, omo_quantity, omo_quantity_1d, repo_net_injection, repo_cumulative, outright_repo_quantity, mlf_quantity; the PBoC monthly statistics: afre_flow + components, afre_stock, afre_stock_growth_pct, m0, m1, m2, the *_yoy_pct, quasi_money, domestic_credit, claims_*, net_foreign_assets, reserve_*, overseas_*).';
COMMENT ON COLUMN stats.macro_classification.name                     IS 'Display name from database/sec_statics/macro_classification.json (e.g. 标普500, 美元指数, 美国国债收益率曲线, 上海金99.99, OMO 7天逆回购利率, 社会融资规模增量).';
COMMENT ON COLUMN stats.macro_classification.sector_id                IS 'L1 macro scope id: US (美国宏观), GLOBAL (全球宏观) or CN (中国宏观 — the PBoC policy side + the PBoC monthly statistics).';
COMMENT ON COLUMN stats.macro_classification.sector_label             IS 'L1 macro scope label (denormalized from catalog): 美国宏观 / 全球宏观 / 中国宏观.';
COMMENT ON COLUMN stats.macro_classification.industry_id              IS 'L2 asset class id: US_RATES | US_EQUITY | US_FX | PRECIOUS_METAL | ENERGY | CRYPTO | CN_POLICY_RATE | CN_LIQUIDITY | CN_SOCIAL_FINANCING | CN_MONEY_CREDIT | CN_OFFICIAL_RESERVE | CN_FOREIGN_HOLDING.';
COMMENT ON COLUMN stats.macro_classification.industry_label           IS 'L2 asset class label (denormalized from catalog): 美债利率 / 美股指数 / 美元汇率 / 贵金属 / 能源 / 加密货币 / 政策利率 / 流动性投放 / 社会融资 / 货币信贷 / 官方储备 / 境外人民币资产.';
COMMENT ON COLUMN stats.macro_classification.industry_slug            IS 'URL-safe slug = LOWER(industry_id), denormalized from catalog.';
COMMENT ON COLUMN stats.macro_classification.is_industry_not_strategy IS 'Always TRUE — macro has no strategy dimension; the classification nav hides its right-hand Strategy column.';
COMMENT ON COLUMN stats.macro_classification.macro_source             IS 'Backing stats table as its static.label_dim (''macro_source'' domain) SMALLINT code: 0 = macro_daily (stats.macro_identity / stats.macro_basic_stats), 1 = us_index (stats.us_index), 2 = us_treasury (stats.us_treasury), 3 = us_short_rate (stats.us_short_rate), 4 = debt_omo, 5 = debt_repo, 6 = debt_outright_repo, 7 = debt_mlf, 8 = debt_lpr (the PBoC policy tables behind stats.v_cn_macro_series), 9 = pboc_afre_flow, 10 = pboc_afre_stock, 11 = pboc_official_reserve, 12 = pboc_depository_corp_survey, 13 = pboc_overseas_rmb_assets (the PBoC month-end statistics tables behind the same view).';
COMMENT ON COLUMN stats.macro_classification.unit                     IS 'Display quote unit (e.g. CNY/克, USD/ozt, USD/MMBtu, USD/bbl, USD, %, pts, 亿元).';
COMMENT ON COLUMN stats.macro_classification.sort_order               IS 'Deterministic display order derived from declaration order in database/sec_statics/macro_classification.json.';
COMMENT ON COLUMN stats.macro_classification.first_date               IS 'Earliest observation date in the backing stats table (refreshed by builds.classification off stats.v_macro_series_identity).';
COMMENT ON COLUMN stats.macro_classification.last_date                IS 'Latest observation date in the backing stats table (refreshed by builds.classification off stats.v_macro_series_identity).';
COMMENT ON COLUMN stats.macro_classification.n_days                   IS 'Total observation-day count in the backing stats table (refreshed by builds.classification off stats.v_macro_series_identity).';
COMMENT ON COLUMN stats.macro_classification.is_active                IS 'TRUE iff the series has >=1 observation within the trailing 365 days in its backing stats table (sparse series — LPR monthly, MLF tenders — count their observation dates). GET /api/macro/themes hides the inactive rows.';

CREATE INDEX IF NOT EXISTS idx_macro_classification_sector_industry
    ON stats.macro_classification (sector_id, industry_id);
