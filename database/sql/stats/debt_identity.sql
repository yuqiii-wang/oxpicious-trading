-- ============================================================================
--  Debt Daily - Split Tables
--  Original: single debt table from schema.sql (pre-split)
--  Split into: debt_calendar, debt_identity, debt_omo, debt_repo,
--              debt_outright_repo, debt_mlf, debt_shibor, debt_treasury
--  Reconstruct via: v_debt_daily view (see 99_reconstruct_views.sql)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- Table: debt_identity
--   Identity of the ChinaBond YIELD CURVES: one row per (curve, session) —
--   which curve published on which trading day, carrying the curve's name.
--   The sibling of index_identity / etf_identity / macro_identity
--   (code, date, name). Since 2026-11-29; until then this table was the
--   date-only session calendar — that role moved to stats.debt_calendar,
--   which the 9 date-keyed leaves now FK to. No leaf FKs to THIS table:
--   it records curve coverage (a curve's first / last / n sessions).
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Which ChinaBond yield curve — the treasury curve or a credit family by rating — was published on which trading day, with each curve's name.
-- tags: debt, 债券, yield curve, 收益率曲线, chinabond, 中债, treasury curve, 国债收益率, identity, 标识, reference, 参考, rates, 利率

CREATE TABLE IF NOT EXISTS stats.debt_identity (
    date                      DATE          NOT NULL,
    code                      TEXT          NOT NULL,
    name                      TEXT          NOT NULL,

    CONSTRAINT pk_debt_identity PRIMARY KEY (code, date),
    CONSTRAINT fk_debt_identity_date FOREIGN KEY (date) REFERENCES stats.debt_calendar(date)
);

-- Date-first scans across all curves (the PK is code-first).
CREATE INDEX IF NOT EXISTS idx_debt_identity_date
    ON stats.debt_identity (date);

COMMENT ON TABLE  stats.debt_identity                IS 'Yield-curve identity: one row per (ChinaBond curve, trading session) with the curve''s name — which curve published on which day. PK (code, date). 13 curves (the treasury curve + the 12 credit curves of static.debt_classification) × the sessions of stats.debt_calendar; written by builds.bond after the curve tables, diffing its own (code, date) keys. Until 2026-11-29 this table was the date-only session calendar — that role is stats.debt_calendar''s now.';
COMMENT ON COLUMN stats.debt_identity.code           IS 'Curve key = static.debt_classification.code (a logical reference — the identity writes only classified curves): ''cgb'' for the treasury curve (stats.debt_treasury), a credit_curve label (''mtn_aaa'' …) for the curves of stats.debt_credit_curve.';
COMMENT ON COLUMN stats.debt_identity.name           IS 'The curve''s display name carried from static.debt_classification.name (中债国债收益率曲线 / 中债中短期票据收益率曲线(AAA)) — one lookup, no join; the role index_identity.name plays for indices.';
