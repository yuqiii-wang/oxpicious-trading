-- ----------------------------------------------------------------------------
-- Table: pboc_afre_flow
--   ← 社会融资规模增量统计表 — Aggregate Financing to the Real Economy
--     (Flow / increment), the PBoC's monthly credit headline: how much
--     financing the financial system extended to the real economy in the
--     month, by instrument
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The monthly increment of aggregate financing to the real economy (social financing, 社融增量) and its breakdown by instrument — RMB and foreign-currency loans, entrusted and trust loans, undiscounted bankers' acceptances, corporate and government bonds, equity financing, ABS and loans written off.
-- tags: cn macro, 中国宏观, social financing, 社会融资规模, AFRE, aggregate financing to the real economy, 社融增量, credit impulse, 信用脉冲, new credit, 新增信贷, RMB loans, 人民币贷款, government bonds, 政府债券, corporate bonds, 企业债券, shadow banking, 影子银行, entrusted loans, 委托贷款, trust loans, 信托贷款, bankers acceptance, 银行承兑汇票, equity financing, 股票融资, monthly, 月度

CREATE TABLE IF NOT EXISTS stats.pboc_afre_flow (
    date                      DATE          NOT NULL,
    -- amounts in 元 (yuan) — the source publishes 亿元, scaled ×1e8 at
    -- build time (2026-12-09 unit consolidation)
    -- 社会融资规模增量 — the AFRE increment total
    afre_flow                 NUMERIC(18,2),
    -- 人民币贷款
    afre_rmb_loans            NUMERIC(18,2),
    -- 外币贷款（折合人民币）
    afre_fx_loans             NUMERIC(18,2),
    -- 委托贷款
    afre_entrusted_loans      NUMERIC(18,2),
    -- 信托贷款
    afre_trust_loans          NUMERIC(18,2),
    -- 未贴现银行承兑汇票
    afre_undiscounted_ba      NUMERIC(18,2),
    -- 企业债券
    afre_corporate_bonds      NUMERIC(18,2),
    -- 政府债券
    afre_government_bonds     NUMERIC(18,2),
    -- 非金融企业境内股票融资
    afre_equity_financing     NUMERIC(18,2),
    -- 存款类金融机构资产支持证券
    afre_abs                  NUMERIC(18,2),
    -- 贷款核销
    afre_loans_written_off    NUMERIC(18,2),

    CONSTRAINT pk_pboc_afre_flow PRIMARY KEY (date),
    CONSTRAINT fk_pboc_afre_flow_date FOREIGN KEY (date) REFERENCES stats.pboc_monthly_identity(date)
);

COMMENT ON TABLE  stats.pboc_afre_flow                IS '社会融资规模增量统计表 — Aggregate Financing to the Real Economy (FLOW / monthly increment), wide month-end grain: the total AFRE increment plus its ten components, all in yuan (元; the source publishes 亿元, scaled ×1e8 at build time — 2026-12-09 unit consolidation). The credit headline of each month — how much financing the financial system extended to the real economy; a component can be NEGATIVE (net repayment: 2026-04 RMB loans −4,006亿). Strongly seasonal (January / quarter-ends spike) — read it year-on-year, never month-on-month. Source downloads.macro.pboc.stats (pbc.gov.cn 调查统计司 → 社会融资规模), built by builds.pboc_stats.';
COMMENT ON COLUMN stats.pboc_afre_flow.date           IS 'Calendar month-end the increment describes.';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_flow      IS '社会融资规模增量 — the AFRE increment total (元): financing the financial system extended to the real economy in the month, the sum of the components below.';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_rmb_loans  IS '人民币贷款 — RMB loans (元), the dominant component (≈ 60–70% of a normal month).';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_fx_loans   IS '外币贷款（折合人民币） — foreign-currency loans converted into RMB (元); small and often negative as the dollar moves.';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_entrusted_loans IS '委托贷款 — entrusted loans (元): a shadow-banking channel, structurally shrinking since 2018.';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_trust_loans IS '信托贷款 — trust loans (元): a shadow-banking channel (the 2018 regulatory squeeze, the property deleveraging since 2021).';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_undiscounted_ba IS '未贴现银行承兑汇票 — undiscounted bankers'' acceptances (元); the most volatile component — swings with bill discounting demand.';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_corporate_bonds IS '企业债券 — net financing of corporate bonds (元), the bond market as a credit channel (含城投).';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_government_bonds IS '政府债券 — government bonds (元): treasury + local-government special/refinancing bonds. The largest swing factor of the total since 2020 — special-bond issuance pacing drives it, so a month''s AFRE miss is often fiscal timing, not credit demand.';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_equity_financing IS '非金融企业境内股票融资 — equity financing on the domestic stock market by non-financial enterprises (元): IPO + refinancing, a direct read of the primary market''s openness.';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_abs        IS '存款类金融机构资产支持证券 — asset-backed securities of depository financial institutions (元).';
COMMENT ON COLUMN stats.pboc_afre_flow.afre_loans_written_off IS '贷款核销 — loans written off (元): counted as financing because a write-off extinguishes the borrower''s debt; a regular, non-discretionary component.';
