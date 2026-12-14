-- ----------------------------------------------------------------------------
-- Table: pboc_overseas_rmb_assets
--   ← 境外机构和个人持有境内人民币金融资产 — Domestic RMB Financial
--     Assets Held by Overseas Entities: the month-end stock of onshore RMB
--     assets held by foreign institutions and individuals, by asset class
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The month-end stock of onshore RMB financial assets held by overseas institutions and individuals — equities, bonds, loans and deposits — the foreign holdings of the domestic Chinese market, with their total.
-- tags: cn macro, 中国宏观, overseas holdings, 境外机构持有, foreign holdings, 外资持股, northbound, 北向, foreign inflows, 外资流入, RMB internationalization, 人民币国际化, onshore bonds, 境内债券, CIBM, foreign exchange, 资本流动, capital flows, portfolio, 股票, equities, bonds, 债券, loans, 贷款, deposits, 存款, monthly, 月度

CREATE TABLE IF NOT EXISTS stats.pboc_overseas_rmb_assets (
    date                      DATE          NOT NULL,
    -- 股票
    overseas_equities         NUMERIC(18,2),
    -- 债券
    overseas_bonds            NUMERIC(18,2),
    -- 贷款
    overseas_loans            NUMERIC(18,2),
    -- 存款
    overseas_deposits         NUMERIC(18,2),
    -- derived in builds.pboc_stats: the four-way sum
    overseas_total            NUMERIC(18,2),

    CONSTRAINT pk_pboc_overseas_rmb_assets PRIMARY KEY (date),
    CONSTRAINT fk_pboc_overseas_rmb_assets_date FOREIGN KEY (date) REFERENCES stats.pboc_monthly_identity(date)
);

COMMENT ON TABLE  stats.pboc_overseas_rmb_assets IS '境外机构和个人持有境内人民币金融资产 — Domestic RMB Financial Assets Held by Overseas Entities, wide month-end grain: the stock of onshore RMB assets held by foreign institutions and individuals in yuan (元; the source publishes 亿元, scaled ×1e8 at build time — 2026-12-09 unit consolidation) by class — equities, bonds, loans, deposits — plus the four-way total. A FLOW read comes from its month-on-month change: a fall in overseas_bonds is foreign selling of onshore bonds (the 2022–24 exit), a rise in overseas_equities foreign buying of A-shares. Source downloads.macro.pboc.stats (pbc.gov.cn 调查统计司 → 货币统计概览), built by builds.pboc_stats.';
COMMENT ON COLUMN stats.pboc_overseas_rmb_assets.date IS 'Calendar month-end the holdings describe.';
COMMENT ON COLUMN stats.pboc_overseas_rmb_assets.overseas_equities IS '股票 — onshore equities held by overseas entities (元): foreign holdings of A-shares (northbound + QFII), valued at market — it moves with the index as well as with flows.';
COMMENT ON COLUMN stats.pboc_overseas_rmb_assets.overseas_bonds IS '债券 — onshore bonds held by overseas entities (元): CIBM direct + Bond Connect holdings; the foreign share of the onshore bond market.';
COMMENT ON COLUMN stats.pboc_overseas_rmb_assets.overseas_loans IS '贷款 — onshore RMB loans held by overseas entities (元).';
COMMENT ON COLUMN stats.pboc_overseas_rmb_assets.overseas_deposits IS '存款 — RMB deposits held by overseas entities onshore (元).';
COMMENT ON COLUMN stats.pboc_overseas_rmb_assets.overseas_total IS 'The four-way total of overseas holdings (元), computed in builds.pboc_stats — never in the API; NULL unless all four components are published.';
