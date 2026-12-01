-- ============================================================================
--  Debt Curve PCA loadings — the day's level / slope / curvature factor
--  loadings per tenor of the ChinaBond treasury curve (long format: one
--  row per (date, tenor)). The shape companion of analysis.debt_curve_pca:
--  that table carries the scores, this one WHAT the factors are on the
--  date — how many yield units each tenor contributes per unit of factor.
--
--    Table: analysis.debt_curve_pca_loadings
--    PK: (date, tenor) — unpartitioned (9 tenors x ~1.7k dates)
--
--  POPULATION
--    analysis.debt_analytics (Python module), written right after its
--    parent date row. ALL INSERTs in Python. Incremental by missing
--    (date, tenor) keys; --force truncates and regenerates.
--
--  SOURCE
--    the expanding-window eigenvectors of the daily changes of
--    stats.debt_treasury (see debt_curve_pca.sql METHOD). Unit-norm,
--    sign-fixed like the labels there: level all positive; slope rises
--    from negative (1Y) to positive (30Y); curvature positive at 2Y.
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The level, slope and curvature factor loadings per tenor of the China treasury yield curve per trading day — the shape of the three principal-component factors on each date.
-- tags: debt, 债券, pca, principal component, 主成分, loadings, 载荷, eigenvector, 特征向量, level, 水平因子, slope, 斜率因子, curvature, 曲度因子, butterfly, 蝶式, yield curve, 收益率曲线, term structure, 期限结构, tenor, 期限, treasury, 国债


CREATE TABLE IF NOT EXISTS analysis.debt_curve_pca_loadings (
    date                DATE          NOT NULL,
    tenor               SMALLINT      NOT NULL,  -- label code (static.label_dim 'bond_tenor'): 1Y..30Y, the nine PCA tenors

    level_load          NUMERIC(8,6)  NOT NULL,  -- level-factor loading at the tenor
    slope_load          NUMERIC(8,6)  NOT NULL,  -- slope-factor loading at the tenor
    curvature_load      NUMERIC(8,6)  NOT NULL,  -- curvature-factor loading at the tenor

    CONSTRAINT pk_debt_curve_pca_loadings PRIMARY KEY (date, tenor),
    CONSTRAINT fk_debt_curve_pca_loadings_date FOREIGN KEY (date)
        REFERENCES analysis.debt_curve_pca(date)
);

COMMENT ON TABLE  analysis.debt_curve_pca_loadings IS 'Level / slope / curvature factor loadings per tenor of the ChinaBond treasury yield curve per trading day (long format, one row per (date, tenor)) — the point-in-time expanding-window eigenvectors of the daily changes of stats.debt_treasury (1Y..30Y), unit-norm and sign-fixed like the factor labels in analysis.debt_curve_pca. Built by analysis.debt_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_curve_pca_loadings.date           IS 'Trading date (joins analysis.debt_curve_pca.date).';
COMMENT ON COLUMN analysis.debt_curve_pca_loadings.tenor          IS 'The curve''s standard tenor as its static.label_dim (''bond_tenor'' domain) SMALLINT code — the nine PCA tenors 1y 2y 3y 5y 7y 10y 15y 20y 30y. Code order is ascending maturity, so ORDER BY tenor IS the curve.';
COMMENT ON COLUMN analysis.debt_curve_pca_loadings.level_load      IS 'Level-factor loading at the tenor (unit-norm; all nine positive). The tenor''s yield change per unit of the orthonormal level factor.';
COMMENT ON COLUMN analysis.debt_curve_pca_loadings.slope_load      IS 'Slope-factor loading at the tenor (negative at the short end, positive at the long end).';
COMMENT ON COLUMN analysis.debt_curve_pca_loadings.curvature_load  IS 'Curvature-factor loading at the tenor (positive around the 2Y-3Y belly, negative at the 1Y and long-end wings).';
