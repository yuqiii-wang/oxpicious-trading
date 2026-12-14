

-- ----------------------------------------------------------------------------
--  Sec Issuers — registry of security issuers
--  For ETFs the issuer is the fund manager (e.g. 南方, 华夏, 国泰).
--  For stocks the issuer is the listed company itself.  Indices have no issuer.
--
--  RENAMED from sec_owners (2026-12-05): "owner" now means the HOLDER side
--  (stats.sec_holders / stats.sec_holder_positions — who holds a security);
--  this table is the who-ISSUES-a-security registry.
--
--  MIGRATED from 07_sec_classification.sql.  Now populated by builds.sec_info
--  (truncate + rebuild each run from sec_issuers.json).
--
--  Source: database/sec_statics/sec_issuers.json (curated, hand-editable cache
--  maintained alongside builds.sec_info).  Each entry carries one or more
--  `aliases` (short-name prefixes used to match the ETF name) and `full_names`
--  (legal entity names that match the CSV `管理人` column exactly).
--
--  stats.sec_classification.issuer_id is a logical (non-FK) reference to this
--  table's `issuer_id` column — populated in-memory by builds.classification
--  (load_issuers + build_issuer_matchers + match_etf_issuer).  No DB join is
--  required at classification time; this table exists for UI/reference joins.
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The registry of security issuers — ETF fund managers and stock companies.
-- tags: issuers, 管理人, fund managers, 基金管理人, reference, 参考

CREATE TABLE IF NOT EXISTS stats.sec_issuers (
    issuer_id                  TEXT          NOT NULL,
    name                      TEXT          NOT NULL,
    type                      SMALLINT,  -- label code (static.label_dim 'sec_owner_type'): 0=fund_manager 1=broker 2=asset_manager 3=insurance 4=bank 5=company 6=other 7=fund 8=state 9=individual (7-9 = the holder-domain extension; the issuer registry itself only uses 0-5)
    aliases                   TEXT[]        NOT NULL DEFAULT '{}',
    full_names                TEXT[]        NOT NULL DEFAULT '{}',

    CONSTRAINT pk_sec_issuers PRIMARY KEY (issuer_id)
);

COMMENT ON TABLE  stats.sec_issuers               IS 'Registry of security issuers (ETF fund managers / issuers, stock companies). Migrated from 07_sec_classification.sql; populated by builds.sec_info (truncate + rebuild from database/sec_statics/sec_issuers.json). Referenced logically (non-FK) by stats.sec_classification.issuer_id.';
COMMENT ON COLUMN stats.sec_issuers.issuer_id      IS 'Stable identifier (slug). Used as the logical FK target by sec_classification.issuer_id.';
COMMENT ON COLUMN stats.sec_issuers.name          IS 'Display name (short form), e.g. 南方, 华夏, 国泰君安.';
COMMENT ON COLUMN stats.sec_issuers.type          IS 'Issuer type as its static.label_dim (''sec_owner_type'' domain) SMALLINT code: 0 = fund_manager, 1 = broker, 2 = asset_manager, 3 = insurance, 4 = bank, 5 = company, 6 = other; codes 7-9 (fund / state / individual) extend the vocabulary for the HOLDER domain (stats.sec_holders / sec_holder_positions) and never occur here. Mapped once at the write boundary from sec_issuers.json; NULL when the source entry carries no type.';
COMMENT ON COLUMN stats.sec_issuers.aliases       IS 'Short-name prefixes used to match ETF names (longest alias wins). e.g. ["南方"] matches "南方中证全指食品交易型...". Includes the name itself by convention.';
COMMENT ON COLUMN stats.sec_issuers.full_names    IS 'Full legal entity names that match the etf_index_map CSV `管理人` column exactly, e.g. ["南方基金管理股份有限公司"].';

CREATE INDEX IF NOT EXISTS idx_sec_issuers_type
    ON stats.sec_issuers (type)
    WHERE type IS NOT NULL;
