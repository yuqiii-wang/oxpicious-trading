-- ----------------------------------------------------------------------------
--  DEBT CLASSIFICATION — the ChinaBond yield curves' debt-type
--  classification, in the STATIC schema (static = the seeded reference
--  data layer: rows land only via the SQL seed files under
--  database/sql/static/, never via a pipeline writer).
--
--  The curve counterpart of stats.sec_classification: SAME column shape
--  (code, name, sector_id / sector_label, industry_id / industry_label /
--  industry_slug, is_industry_not_strategy), so the classification nav's
--  shared tree builder serves the nav's "debt" mode off it unchanged.
--  Two levels — the tree of the DataViz ChinaBond Yield Curves panel:
--    L1 sector   — the RISK CLASS:  RATES 利率债  |  CREDIT 信用债
--    L2 industry — the CURVE FAMILY: CGB 国债 | MTN 中短期票据 |
--                  LGFV 城投债 | T2 二级资本债 | NCD 同业存单
--    L3 item     — one row: the curve itself, by rating where graded
--  Unlike securities (keyword RULES over thousands of names —
--  database/sec_statics/classification_rules), this universe is ENUMERATED
--  (the 13 curves downloads.bond.chinabond fetches), so the source of
--  record is the seed file 10_chinabond_curves.sql beside this DDL — no
--  rule engine. A new curve = one seed row (plus its label_dim mirrors).
--
--  THE LINK TO THE YIELD CURVES ("which table holds the curve's rows"):
--    credit_curve  stats.debt_credit_curve.credit_curve — the curve's LONG
--                  rows (date x credit_curve x tenor). NULL = the treasury
--                  curve, whose rows are the WIDE stats.debt_treasury (one
--                  cb_<tenor> column per tenor).
--    code          stats.debt_identity.code — the sessions the curve
--                  published (a logical reference: the identity writes only
--                  classified curves; no cross-schema FK by convention).
--  stats.v_debt_curve reads through both into ONE long series per curve.
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The debt-type classification of the ChinaBond yield curves — rates versus credit, by curve family and rating — and where each curve's yield rows live.
-- tags: debt, 债券, classification, 分类, yield curve, 收益率曲线, chinabond, 中债, credit, 信用债, rates, 利率债, rating, 评级, reference, 参考

CREATE TABLE IF NOT EXISTS static.debt_classification (
    code                      TEXT          NOT NULL,
    name                      TEXT          NOT NULL,
    sector_id                 TEXT          NOT NULL,
    sector_label              TEXT          NOT NULL,
    industry_id               TEXT          NOT NULL,
    industry_label            TEXT          NOT NULL,
    industry_slug             TEXT          NOT NULL,
    is_industry_not_strategy  BOOLEAN       NOT NULL DEFAULT TRUE,
    credit_curve              SMALLINT,
    credit_rating             SMALLINT,

    CONSTRAINT pk_debt_classification PRIMARY KEY (code),
    -- A credit curve rides stats.debt_credit_curve (join key present);
    -- a rates curve is the wide stats.debt_treasury table (no key).
    CONSTRAINT chk_debt_classification_credit_key
        CHECK ((sector_id = 'CREDIT') = (credit_curve IS NOT NULL))
);

COMMENT ON TABLE  static.debt_classification                IS 'The debt-type classification of the ChinaBond yield curves — the curve counterpart of stats.sec_classification (same column shape). L1 sector = the risk class (RATES 利率债 / CREDIT 信用债), L2 industry = the curve family (CGB / MTN / LGFV / T2 / NCD), one row per curve. ENUMERATED reference data, seeded (and re-seeded) from database/sql/static/debt_classification/10_chinabond_curves.sql — the seed file is the source of record; never hand-UPDATE the rows. Serves the classification nav''s debt-mode tree (GET /api/analysis/debt/themes) and names stats.debt_identity.';
COMMENT ON COLUMN static.debt_classification.code           IS 'Curve key — the stats.debt_identity.code the curve publishes under. ''cgb'' = the treasury curve (stats.debt_treasury); every other code is a credit_curve label (''mtn_aaa'' …) and IS the downloads'' curve_key / source-file prefix (chinabond_bzqx_<key>_YYYY).';
COMMENT ON COLUMN static.debt_classification.name           IS 'The curve''s display name (中债国债收益率曲线 / 中债中短期票据收益率曲线(AAA)) — carried verbatim onto stats.debt_identity.name by builds.bond.';
COMMENT ON COLUMN static.debt_classification.sector_id      IS 'L1: the RISK class. RATES 利率债 = the risk-free treasury curve; CREDIT 信用债 = the credit curves priced against it (their spread is credit minus rates).';
COMMENT ON COLUMN static.debt_classification.sector_label   IS 'L1 label (denormalized): 利率债 / 信用债.';
COMMENT ON COLUMN static.debt_classification.industry_id    IS 'L2: the CURVE FAMILY. CGB 国债 | MTN 中短期票据 | LGFV 城投债 | T2 二级资本债 | NCD 同业存单 — the DataViz ChinaBond Yield Curves panel''s family toggle.';
COMMENT ON COLUMN static.debt_classification.industry_label IS 'L2 label (denormalized): 国债 / 中短期票据 / 城投债 / 二级资本债 / 同业存单.';
COMMENT ON COLUMN static.debt_classification.industry_slug IS 'URL-safe slug = LOWER(industry_id): cgb, mtn, lgbv, t2, ncd.';
COMMENT ON COLUMN static.debt_classification.is_industry_not_strategy IS 'Always TRUE — every curve is industry-primary (risk class → family); the tree has no strategy column.';
COMMENT ON COLUMN static.debt_classification.credit_curve  IS 'THE LINK to the curve''s yield rows: the stats.debt_credit_curve.credit_curve code (static.label_dim ''credit_curve'' domain) its LONG rows carry. NULL for the treasury curve — its rows are the WIDE stats.debt_treasury table. Code order is family order then rating high → low, so ORDER BY credit_curve NULLS FIRST is the display order.';
COMMENT ON COLUMN static.debt_classification.credit_rating IS 'The curve''s rating as its static.label_dim (''credit_rating'' domain) SMALLINT code — 0 aaa, 1 aaa_minus, 2 aa_plus, 3 aa, 4 aa_2 (code order = rating high → low). NULL for the un-rated treasury curve. AA(2) is ChinaBond''s second layer inside the AA grade — its weaker half.';
