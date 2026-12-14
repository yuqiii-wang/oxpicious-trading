-- ============================================================================
--  Sec Holders — registry of security HOLDER entities
--
--  The entities that APPEAR IN holder lists: a stock's 前十大股东 and an
--  ETF's 前十名基金份额持有人 (e.g. 中央汇金, 香港中央结算, fund products,
--  natural persons). Distinct from stats.sec_issuers, which registers the
--  security's own ISSUER (fund manager / listed company): a fund manager
--  issues its ETFs; this table records who HOLDS the securities.
--
--  Populated by builds.financial_report (upsert each run from the holder
--  tables parsed out of the downloaded SZSE/SSE periodic-report PDFs).
--  holder_id = the normalized canonical Chinese name — stable, because
--  reports print full legal names (a rename is a different entity).
--  The normalization is ONE function (builds/financial_report/
--  holder_registry.normalize_holder_name, shared with the extractor):
--  full-width brackets / percent folded, the dash family (hyphen / en /
--  em dash) folded to － U+FF0D, whitespace dropped only next to CJK /
--  full-width text (Latin word spaces and the spaces around brackets are
--  kept — UBS (LUX) EQUITY FUND), and the printed table's debris stripped
--  (a leading rank prefix, a footnote marker 注N, trailing scrap, a digit
--  run fused onto the name). Two ids therefore never differ by dash width,
--  a rank prefix or a footnote alone.
--
--  stats.sec_holder_positions.holder_id is a logical (non-FK) reference
--  to this table's holder_id — matched in-memory by the parser (exact
--  match against holder_id / name / aliases; every position row carries
--  the printed holder_name, normalized by the same function).
--
--  The registry is DERIVED from the position rows: a registry row no
--  position row references is pruned by every run (a stale key left by a
--  normalization change or by a --force reload).
--
--  type / sub_type are DERIVED, never hand-set or sticky: the verdict of
--  the JSON rule database/sec_statics/holder_type_rules.json over the
--  holder name + the 股东性质 natures observed on its position rows
--  (builds.financial_report — the closing type pass re-derives the holders
--  a run wrote; `--reclassify` re-derives the whole registry and mirrors
--  it onto stats.sec_holder_positions).
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Registry of security holder entities — shareholders and fund holders named in periodic-report top-10 lists.
-- tags: holders, 股东, shareholders, 持有人, fund holders, 基金持有人, top10, 前十大股东, 中央汇金, reference, 参考, state-owned, 国资, 国有保险

CREATE TABLE IF NOT EXISTS stats.sec_holders (
    holder_id                 TEXT          NOT NULL,
    name                      TEXT          NOT NULL,
    type                      SMALLINT,  -- label code (static.label_dim 'sec_owner_type'): 0=fund_manager 1=broker 2=asset_manager 3=insurance 4=bank 5=company 6=other 7=fund 8=state 9=individual
    sub_type                  SMALLINT,  -- label code (static.label_dim 'sec_owner_sub_type', selected by type): state_fund=0 state_insurance=1 state_bank=2 state_broker=3 state_fund_manager=4 state_asset_manager=5 state_company=6; NULL = not state-owned
    aliases                   TEXT[]        NOT NULL DEFAULT '{}',

    CONSTRAINT pk_sec_holders PRIMARY KEY (holder_id)
);

COMMENT ON TABLE  stats.sec_holders               IS 'Registry of security HOLDER entities (shareholders / fund holders named in periodic-report top-10 lists, e.g. 中央汇金). Distinct from stats.sec_issuers (the issuer registry). Populated by builds.financial_report; referenced logically (non-FK) by stats.sec_holder_positions.holder_id.';
COMMENT ON COLUMN stats.sec_holders.holder_id     IS 'Stable identifier = the normalized canonical Chinese name (holder_registry.normalize_holder_name: brackets / percent folded, the dash family folded to － U+FF0D, whitespace dropped only next to CJK text — Latin word spaces and bracket spaces kept, printed table debris stripped — leading rank prefix, footnote marker 注N, trailing scrap, fused digit run). Reports print full legal names, so name-as-id is stable; a rename is a different entity. Rows no stats.sec_holder_positions row references are pruned each run.';
COMMENT ON COLUMN stats.sec_holders.name          IS 'Canonical display name, e.g. 中央汇金投资有限责任公司, 香港中央结算有限公司.';
COMMENT ON COLUMN stats.sec_holders.type          IS 'Holder entity type as its static.label_dim (''sec_owner_type'' domain) SMALLINT code: 0 = fund_manager, 1 = broker, 2 = asset_manager, 3 = insurance, 4 = bank, 5 = company, 6 = other, 7 = fund (pooled products: 基金产品 / 资管计划 / 信托计划 / 年金 / 理财), 8 = state (汇金 / 证金 / 社保基金 / 财政部-style central-state institutions), 9 = individual (natural persons). DERIVED: the verdict of database/sec_statics/holder_type_rules.json over the holder name + its observed natures — the class of whoever OWNS the account (a custodian-prefixed fund product is fund, an insurer''s own account is insurance); NULL until a run derived it.';
COMMENT ON COLUMN stats.sec_holders.sub_type      IS 'Holder sub type, static.label_dim (''sec_owner_sub_type'' domain) SMALLINT code selected by type (the external_resource_audit parent-selection pattern): state_fund=0, state_insurance=1, state_bank=2, state_broker=3, state_fund_manager=4, state_asset_manager=5, state_company=6 — state_<business> = a state-owned entity at that business class (国有法人 nature or a central-state institution name; type=state institutions of a fund/investment-platform shape carry state_fund). NULL = not state-owned / unclassified. Set by the same rule file as type (its state_owned section).';
COMMENT ON COLUMN stats.sec_holders.aliases       IS 'Verbatim name variants seen in reports that map to this entity (matched at parse time; includes the canonical name by convention).';

CREATE INDEX IF NOT EXISTS idx_sec_holders_type
    ON stats.sec_holders (type)
    WHERE type IS NOT NULL;
