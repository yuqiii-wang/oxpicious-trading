-- ----------------------------------------------------------------------------
-- Table: pboc_afre_stock
--   ← 社会融资规模存量统计表 — Aggregate Financing to the Real Economy
--     (Stock / outstanding): the month-end OUTSTANDING of social financing
--     by instrument, each with the PBoC's own year-on-year growth rate
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The month-end outstanding stock of aggregate financing to the real economy (social financing stock, 社融存量) in yuan with the PBoC's year-on-year growth rate, in total and by instrument — loans, shadow-banking channels, corporate and government bonds, equity financing.
-- tags: cn macro, 中国宏观, social financing, 社会融资规模存量, AFRE, aggregate financing to the real economy, 社融存量, outstanding stock, 存量, credit growth, 社融增速, yoy growth, 同比增速, RMB loans, 人民币贷款, government bonds, 政府债券, corporate bonds, 企业债券, shadow banking, 影子银行, leverage, 杠杆, monthly, 月度

CREATE TABLE IF NOT EXISTS stats.pboc_afre_stock (
    date                      DATE          NOT NULL,
    -- amounts in 元 (yuan) — the source publishes 万亿元, scaled ×1e12 at
    -- build time (2026-12-09 unit consolidation); growth rates stay %
    -- 社会融资规模存量 and its 增速 (%)
    afre_stock                NUMERIC(18,2),
    afre_stock_growth_pct     NUMERIC(7,2),
    -- 人民币贷款
    afre_rmb_loans_stock      NUMERIC(18,2),
    afre_rmb_loans_growth_pct NUMERIC(7,2),
    -- 外币贷款（折合人民币）
    afre_fx_loans_stock       NUMERIC(18,2),
    afre_fx_loans_growth_pct  NUMERIC(7,2),
    -- 委托贷款
    afre_entrusted_loans_stock      NUMERIC(18,2),
    afre_entrusted_loans_growth_pct NUMERIC(7,2),
    -- 信托贷款
    afre_trust_loans_stock      NUMERIC(18,2),
    afre_trust_loans_growth_pct NUMERIC(7,2),
    -- 未贴现银行承兑汇票
    afre_undiscounted_ba_stock      NUMERIC(18,2),
    afre_undiscounted_ba_growth_pct NUMERIC(7,2),
    -- 企业债券
    afre_corporate_bonds_stock      NUMERIC(18,2),
    afre_corporate_bonds_growth_pct NUMERIC(7,2),
    -- 政府债券
    afre_government_bonds_stock      NUMERIC(18,2),
    afre_government_bonds_growth_pct NUMERIC(7,2),
    -- 非金融企业境内股票
    afre_equity_financing_stock      NUMERIC(18,2),
    afre_equity_financing_growth_pct NUMERIC(7,2),
    -- 存款类金融机构资产支持证券
    afre_abs_stock      NUMERIC(18,2),
    afre_abs_growth_pct NUMERIC(7,2),
    -- 贷款核销
    afre_loans_written_off_stock      NUMERIC(18,2),
    afre_loans_written_off_growth_pct NUMERIC(7,2),

    CONSTRAINT pk_pboc_afre_stock PRIMARY KEY (date),
    CONSTRAINT fk_pboc_afre_stock_date FOREIGN KEY (date) REFERENCES stats.pboc_monthly_identity(date)
);

COMMENT ON TABLE  stats.pboc_afre_stock               IS '社会融资规模存量统计表 — Aggregate Financing to the Real Economy (STOCK / outstanding), wide month-end grain: the month-end outstanding in yuan (元; the source publishes 万亿元, scaled ×1e12 at build time — 2026-12-09 unit consolidation) and the PBoC''s own year-on-year growth rate in % for the total and each of the ten instruments. The growth rates are the PUBLISHED figures (not computed here) — the standard "社融增速" read, comparable across the whole history. Source downloads.macro.pboc.stats (pbc.gov.cn 调查统计司 → 社会融资规模), built by builds.pboc_stats.';
COMMENT ON COLUMN stats.pboc_afre_stock.date          IS 'Calendar month-end the stock describes.';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_stock    IS '社会融资规模存量 — the AFRE outstanding total (元): the real economy''s financing balance from the financial system.';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_stock_growth_pct IS 'The PBoC''s published year-on-year growth of the AFRE stock (%). The headline credit-growth number; its trend, not the monthly increment, is the credit cycle.';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_rmb_loans_stock IS '人民币贷款 outstanding (元).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_rmb_loans_growth_pct IS 'Published year-on-year growth of RMB loans outstanding (%).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_fx_loans_stock IS '外币贷款（折合人民币） outstanding (元).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_fx_loans_growth_pct IS 'Published year-on-year growth of foreign-currency loans outstanding (%).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_entrusted_loans_stock IS '委托贷款 outstanding (元) — a shadow-banking channel.';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_entrusted_loans_growth_pct IS 'Published year-on-year growth of entrusted loans outstanding (%).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_trust_loans_stock IS '信托贷款 outstanding (元) — a shadow-banking channel.';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_trust_loans_growth_pct IS 'Published year-on-year growth of trust loans outstanding (%).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_undiscounted_ba_stock IS '未贴现银行承兑汇票 outstanding (元).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_undiscounted_ba_growth_pct IS 'Published year-on-year growth of undiscounted bankers'' acceptances outstanding (%).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_corporate_bonds_stock IS '企业债券 outstanding (元).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_corporate_bonds_growth_pct IS 'Published year-on-year growth of corporate bonds outstanding (%).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_government_bonds_stock IS '政府债券 outstanding (元) — the fastest-growing component since 2020 (special-bond issuance).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_government_bonds_growth_pct IS 'Published year-on-year growth of government bonds outstanding (%).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_equity_financing_stock IS '非金融企业境内股票 financing outstanding (元).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_equity_financing_growth_pct IS 'Published year-on-year growth of domestic equity financing by non-financial enterprises (%).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_abs_stock IS '存款类金融机构资产支持证券 outstanding (元).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_abs_growth_pct IS 'Published year-on-year growth of asset-backed securities of depository institutions (%).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_loans_written_off_stock IS '贷款核销 outstanding (元).';
COMMENT ON COLUMN stats.pboc_afre_stock.afre_loans_written_off_growth_pct IS 'Published year-on-year growth of loans written off (%).';
