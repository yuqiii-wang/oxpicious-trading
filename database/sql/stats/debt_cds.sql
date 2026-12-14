
-- ----------------------------------------------------------------------------
-- Table: debt_cds
--   ← ChinaMoney CDS index daily quotes (CFETS-SHCH CDS指数), LONG format:
--     one row per (date, index, tenor)
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The CFETS-SHCH CDS index family (CFETS-SHCH CDS指数) daily closes per index and tenor — China's credit default swap index quotes published by ChinaMoney (chinamoney.com.cn): the high-grade index, the private-enterprise index and the three CBR thematic indexes (Yangtze River Delta, sci-tech, carbon-neutral), each a term structure of 3M..5Y quoted in basis points.
-- tags: debt, 债券, CDS, CDS指数, credit default swap, 信用违约互换, credit risk, 信用风险, credit spread, 信用利差, ChinaMoney, 中国货币网, CFETS, SHCH, 高等级, 民企, 长三角, 科创, 碳中和

CREATE TABLE IF NOT EXISTS stats.debt_cds (
    date            DATE          NOT NULL,
    cds_index       SMALLINT      NOT NULL,  -- label code (static.label_dim 'cds_index')
    tenor           SMALLINT      NOT NULL,  -- label code (static.label_dim 'bond_tenor')
    index_bp        NUMERIC(10,4),

    CONSTRAINT pk_debt_cds PRIMARY KEY (date, cds_index, tenor),
    CONSTRAINT fk_debt_cds_date FOREIGN KEY (date) REFERENCES stats.debt_calendar(date)
);

-- The series-extraction path (one index x tenor over time) — the PK leads
-- with date, which only serves date-range scans.
CREATE INDEX IF NOT EXISTS idx_debt_cds_index_tenor_date
    ON stats.debt_cds (cds_index, tenor, date);

COMMENT ON TABLE  stats.debt_cds IS 'ChinaMoney (中国货币网) CDS index family, long format: one row per (trading date, index, tenor). The CFETS-SHCH CDS指数 published on chinamoney.com.cn/chinese/cdsindx — five credit default swap indexes tracking the interbank CDS market: the high-grade index (CFETS-SHCH-GTHT高等级), the private-enterprise index (CFETS-SHCH民企) and three thematic CFETS-SHCH-CBR indexes (长三角区域 / 科创 / 碳中和). Each publishes a daily term structure quoted in basis points (价格(BP)) — a rising quote = widening perceived credit risk of the index basket. Built by builds.bond from temps/chinamoney/cds/ (downloads.bond.cds_daily / cds_archive).';
COMMENT ON COLUMN stats.debt_cds.cds_index IS 'WHICH CDS index the row quotes, as its static.label_dim (''cds_index'' domain) SMALLINT code — 0 high_grade (CFETS-SHCH-GTHT高等级CDS指数, High Grade), 1 private_ent (CFETS-SHCH民企CDS指数, Private Enterprise), 2 yrd (CFETS-SHCH-CBR长三角区域CDS指数, Yangtze River Delta), 3 sci_tech (CFETS-SHCH-CBR科创CDS指数, Science and Technology Innovation), 4 carbon_neutral (CFETS-SHCH-CBR碳中和CDS指数, Carbon-Neutral). Code order is the site''s index tab order (the CDSIndexList record order). Decode to strings only at the API boundary (data_viz label-codes).';
COMMENT ON COLUMN stats.debt_cds.tenor IS 'The index quote''s tenor as its static.label_dim (''bond_tenor'' domain) SMALLINT code — the CDS family publishes a subset of the standard tokens: 3m (code 8), 6m (11), 9m (14), 1y (17), 2y (18), 3y (19), 4y (20), 5y (21). The high-grade index quotes 3M/6M/1Y/2Y/3Y/4Y/5Y; the others quote 3M/6M/9M/1Y/2Y/3Y (科创 and 碳中和 add 5Y). A missing (index, tenor) row means that tenor is not published for the index — never interpolated.';
COMMENT ON COLUMN stats.debt_cds.index_bp IS 'The index close for the (index, tenor) on the date, in basis points (the site''s 价格(BP) column, source field cdIndxVl). Never NULL: a tenor with no published quote has no row.';
