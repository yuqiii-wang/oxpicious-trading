-- ----------------------------------------------------------------------------
-- Table: pboc_depository_corp_survey
--   ← 存款性公司概览 — Depository Corporations Survey: the PBoC's month-end
--     money & banking balance sheet (M0 / M1 / M2, deposits, domestic
--     credit by sector, net foreign assets) in 元, plus the derived
--     year-on-year money growth
--
--  CALIBER NOTES (the source's own revisions — rows keep the definition
--  the PBoC published for that month):
--   • M1 was REDEFINED from 2025-01 (adds personal demand deposits + the
--     non-bank payment institutions' customer provisions). m1 through
--     2024-12 is the OLD definition; m1_yoy_pct is computed on a
--     same-caliber base (see the column comments).
--   • The deposit rows changed shape with it: 单位活期/定期存款 (corporate
--     only) through 2024-12, 活期/定期存款 (corporate + personal) from
--     2025-01 — kept as SEPARATE columns, never merged.
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The PBoC's Depository Corporations Survey at each month-end — the money supply M0, M1 and M2 with their year-on-year growth, deposits by kind, domestic credit broken down by sector (government, non-financial, other financial), net foreign assets, bonds and capital, in yuan.
-- tags: cn macro, 中国宏观, money supply, 货币供应量, M0, M1, M2, 狭义货币, 广义货币, money growth, 货币增速, M1 M2 scissors, M1-M2剪刀差, deposits, 存款, demand deposits, 活期存款, time deposits, 定期存款, domestic credit, 国内信贷, claims on government, 对政府债权, net foreign assets, 国外净资产, depository corporations, 存款性公司概览, liquidity, 流动性, monthly, 月度

CREATE TABLE IF NOT EXISTS stats.pboc_depository_corp_survey (
    date                      DATE          NOT NULL,
    -- --- Assets of the depository corporations ---
    -- 国外净资产
    net_foreign_assets        NUMERIC(18,2),
    -- 国内信贷 and its three sector claims
    domestic_credit           NUMERIC(18,2),
    claims_on_government      NUMERIC(18,2),
    claims_on_nonfin_sectors  NUMERIC(18,2),
    claims_on_other_fin_sectors NUMERIC(18,2),
    -- --- Money (liabilities): 货币和准货币 = M2, 货币 = M1, 流通中货币 = M0 ---
    m2                        NUMERIC(18,2),
    m1                        NUMERIC(18,2),
    m0                        NUMERIC(18,2),
    -- inside M1: 活期存款 by definition era (separate columns — see the header)
    corporate_demand_deposits NUMERIC(18,2),
    demand_deposits           NUMERIC(18,2),
    -- 非银行支付机构客户备付金
    payment_provisions        NUMERIC(18,2),
    -- --- 准货币 (quasi money = M2 − M1) and its deposit rows ---
    quasi_money               NUMERIC(18,2),
    corporate_time_deposits   NUMERIC(18,2),
    time_deposits             NUMERIC(18,2),
    -- 个人存款 (through 2024-12 only)
    personal_deposits         NUMERIC(18,2),
    -- 其他存款
    other_deposits            NUMERIC(18,2),
    -- 不纳入广义货币的存款
    deposits_excluded_m2      NUMERIC(18,2),
    -- --- Other liabilities / capital: 债券, 实收资本, 其他（净） ---
    bonds                     NUMERIC(18,2),
    paid_in_capital           NUMERIC(18,2),
    other_items_net           NUMERIC(18,2),
    -- --- Derived in builds.pboc_stats (never in the API): year-on-year growth, % ---
    m0_yoy_pct                NUMERIC(7,2),
    m1_yoy_pct                NUMERIC(7,2),
    m2_yoy_pct                NUMERIC(7,2),
    -- --- The PBoC's own comparable-caliber M1 appendix (2025 table, 2024 months) ---
    m1_comparable_balance     NUMERIC(18,2),
    m1_comparable_yoy_pct     NUMERIC(7,2),

    CONSTRAINT pk_pboc_depository_corp_survey PRIMARY KEY (date),
    CONSTRAINT fk_pboc_depository_corp_survey_date FOREIGN KEY (date) REFERENCES stats.pboc_monthly_identity(date)
);

COMMENT ON TABLE  stats.pboc_depository_corp_survey IS '存款性公司概览 — Depository Corporations Survey, wide month-end grain: the PBoC''s money & banking balance sheet in yuan (元; the source publishes 亿元, scaled ×1e8 at build time — 2026-12-09 unit consolidation) — net foreign assets, domestic credit by sector, the money supply M0 / M1 / M2 and the deposits inside them, bonds, paid-in capital and other items (net) — plus the derived year-on-year money growth and the PBoC''s comparable-caliber M1 appendix. Each row keeps the DEFINITION the PBoC published for that month (M1 redefined from 2025-01 — see m1). Source downloads.macro.pboc.stats (pbc.gov.cn 调查统计司 → 货币统计概览), built by builds.pboc_stats.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.date IS 'Calendar month-end the balance sheet describes.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.net_foreign_assets IS '国外净资产 — net foreign assets of the depository corporations (元): the domestic-currency counterpart of the banking system''s net foreign assets, dominated by the PBoC''s reserve purchases.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.domestic_credit IS '国内信贷 — domestic credit (元) = claims on government (net) + claims on non-financial sectors + claims on other financial sectors.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.claims_on_government IS '对政府债权（净） — claims on government, net (元): the banking system''s government-bond holdings, the fastest-growing credit item since 2020.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.claims_on_nonfin_sectors IS '对非金融部门债权 — claims on non-financial sectors (元): loans + bonds to households and non-financial firms — the real-economy credit stock.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.claims_on_other_fin_sectors IS '对其他金融部门债权 — claims on other financial sectors (元): lending to non-bank financial institutions.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.m2 IS '货币和准货币 — M2, broad money (元). Definition stable across the whole history.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.m1 IS '货币 — M1, narrow money (元). CALIBER BREAK at 2025-01: through 2024-12 the pre-revision definition (M0 + corporate demand deposits); from 2025-01 the revised definition (M0 + corporate AND personal demand deposits + non-bank payment institutions'' customer provisions — the PBoC note in the 2025 table). The level steps up ≈ 60% between 2024-12 and 2025-01 BY DEFINITION, not by flows — never compare the level across that boundary; use m1_yoy_pct or m1_comparable_balance.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.m0 IS '流通中货币 — M0, currency in circulation (元). Strongly seasonal around Chinese New Year.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.corporate_demand_deposits IS '单位活期存款 — corporate demand deposits (元): the demand-deposit component of M1 THROUGH 2024-12 (the pre-revision M1 = M0 + this row). NULL from 2025-01, when the source replaced the row with 活期存款.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.demand_deposits IS '活期存款 — demand deposits (元), corporate + personal: the demand-deposit component of the revised M1 FROM 2025-01. NULL through 2024-12 (the source published corporate demand deposits only — corporate_demand_deposits). Not the same item — never splice the two columns.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.payment_provisions IS '非银行支付机构客户备付金 — customer provisions received by non-bank payment institutions (元): a component of the revised M1 from 2025-01. NULL before.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.quasi_money IS '准货币 — quasi money (元) = M2 − M1: time deposits and savings. Its level inherits the M1 caliber break (quasi money DROPS by the personal demand deposits moved into M1).';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.corporate_time_deposits IS '单位定期存款 — corporate time deposits (元), through 2024-12. NULL from 2025-01.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.time_deposits IS '定期存款 — time deposits (元), corporate + personal, from 2025-01. NULL through 2024-12.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.personal_deposits IS '个人存款 — personal deposits (元): demand + time household deposits, published through 2024-12 only. NULL from 2025-01, when the source split households into the demand / time deposit rows.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.other_deposits IS '其他存款 — other deposits (元).';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.deposits_excluded_m2 IS '不纳入广义货币的存款 — deposits excluded from broad money (元).';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.bonds IS '债券 — bonds (元): the depository corporations'' bond liabilities.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.paid_in_capital IS '实收资本 — paid-in capital (元).';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.other_items_net IS '其他（净） — other items, net (元): the balance-sheet balancing item.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.m0_yoy_pct IS 'M0 year-on-year growth (%, computed in builds.pboc_stats — never in the API): m0 / m0 twelve months earlier − 1. NULL for the first twelve months of history or when either side is unpublished.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.m1_yoy_pct IS 'M1 year-on-year growth (%, computed in builds.pboc_stats — never in the API), on a SAME-CALIBER base: m1 / base − 1 where the base is m1_comparable_balance when the PBoC published one for the base month (the retrospectively revised 2024 balances), else m1. So every 2025 month is measured against the revised-caliber 2024 month (2025-01 = +0.4%, the PBoC''s published rate) — a naive level ratio would read +62% there. Pre-2025 growth is the old-definition growth, as the PBoC published it at the time.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.m2_yoy_pct IS 'M2 year-on-year growth (%, computed in builds.pboc_stats — never in the API): m2 / m2 twelve months earlier − 1.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.m1_comparable_balance IS 'The PBoC''s retrospectively revised M1 balance on the comparable (new) caliber (元) — the appendix of the 2025 table (按可比口径回溯后 2024 年各月末 M1 可比余额), published for the 2024 month-ends only. It is the base of m1_yoy_pct for the 2025 months. NULL where the source publishes none.';
COMMENT ON COLUMN stats.pboc_depository_corp_survey.m1_comparable_yoy_pct IS 'The PBoC''s own year-on-year growth of the comparable-caliber M1 for the same months (%, the source decimal ×100) — the official bridge across the 2025 revision. NULL where the source publishes none.';
