-- ----------------------------------------------------------------------------
-- Table: pboc_official_reserve
--   ← 官方储备资产 — Official Reserve Assets: the PBoC's month-end
--     reserve assets in two denominations — 亿美元 (100 million USD) and
--     亿SDR (100 million SDR) — plus the gold weight in 万盎司
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The PBoC's official reserve assets at each month-end — foreign-exchange reserves, IMF reserve position, SDR holdings, gold (in 100 million USD and SDR, plus its weight in ten-thousand troy ounces), other reserve assets and the total.
-- tags: cn macro, 中国宏观, official reserve assets, 官方储备, FX reserves, 外汇储备, foreign exchange reserves, SAFE, 国家外汇管理局, gold reserves, 黄金储备, gold accumulation, 黄金增持, SDR, special drawing rights, 特别提款权, IMF reserve position, 基金组织储备头寸, balance of payments, 国际收支, currency intervention, 外汇干预, monthly, 月度

CREATE TABLE IF NOT EXISTS stats.pboc_official_reserve (
    date                      DATE          NOT NULL,
    -- 1. 外汇储备 (亿美元 / 亿SDR)
    reserve_fx                NUMERIC(12,2),
    reserve_fx_sdr            NUMERIC(12,2),
    -- 2. 基金组织储备头寸 (亿美元 / 亿SDR)
    reserve_imf_position      NUMERIC(12,2),
    reserve_imf_position_sdr  NUMERIC(12,2),
    -- 3. 特别提款权 (亿美元 / 亿SDR)
    reserve_sdr_holdings      NUMERIC(12,2),
    reserve_sdr_holdings_sdr  NUMERIC(12,2),
    -- 4. 黄金 — market value (亿美元 / 亿SDR) and weight (万盎司)
    reserve_gold              NUMERIC(12,2),
    reserve_gold_sdr           NUMERIC(12,2),
    reserve_gold_10k_oz       NUMERIC(12,2),
    -- 5. 其他储备资产 (亿美元 / 亿SDR)
    reserve_other             NUMERIC(12,2),
    reserve_other_sdr         NUMERIC(12,2),
    -- 合计 (亿美元 / 亿SDR)
    reserve_total             NUMERIC(12,2),
    reserve_total_sdr         NUMERIC(12,2),

    CONSTRAINT pk_pboc_official_reserve PRIMARY KEY (date),
    CONSTRAINT fk_pboc_official_reserve_date FOREIGN KEY (date) REFERENCES stats.pboc_monthly_identity(date)
);

COMMENT ON TABLE  stats.pboc_official_reserve           IS '官方储备资产 — Official Reserve Assets, wide month-end grain: the PBoC''s reserve assets in 亿美元 (100 million USD) AND 亿SDR (100 million SDR — published since 2016-04), plus the gold weight in 万盎司 (10k troy ounces). reserve_fx is THE 外汇储备 headline; reserve_gold moves with both the gold price (valuation) and the PBoC''s purchases — reserve_gold_10k_oz isolates the purchases. Source downloads.macro.pboc.stats (pbc.gov.cn 调查统计司 → 货币统计概览), built by builds.pboc_stats.';
COMMENT ON COLUMN stats.pboc_official_reserve.date     IS 'Calendar month-end the reserves describe.';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_fx IS '外汇储备 — foreign-currency reserves (亿美元): the headline FX reserves. Falls with USD/valuation of the non-USD basket and with intervention sales.';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_fx_sdr IS 'Foreign-currency reserves in 亿SDR — the same stock denominated in SDRs, which strips most of the dollar''s own move.';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_imf_position IS '基金组织储备头寸 — the reserve position in the IMF (亿美元).';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_imf_position_sdr IS 'The IMF reserve position in 亿SDR.';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_sdr_holdings IS '特别提款权 — SDR holdings (亿美元).';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_sdr_holdings_sdr IS 'SDR holdings in 亿SDR (the native unit of an SDR allocation).';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_gold IS '黄金 — gold at market value (亿美元). Rises with the gold price AND with purchases — read it together with reserve_gold_10k_oz.';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_gold_sdr IS 'Gold at market value in 亿SDR.';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_gold_10k_oz IS '黄金 weight in 万盎司 (10,000 troy ounces). A step up = the PBoC BOUGHT gold; flat = holding. The cleanest purchase signal in the table.';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_other IS '其他储备资产 — other reserve assets (亿美元); small and can be negative.';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_other_sdr IS 'Other reserve assets in 亿SDR.';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_total IS '合计 — total reserve assets (亿美元) = FX + IMF position + SDRs + gold + other.';
COMMENT ON COLUMN stats.pboc_official_reserve.reserve_total_sdr IS 'Total reserve assets in 亿SDR.';
