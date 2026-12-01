-- ============================================================================
--  Debt Curve PCA (国债收益率曲线主成分) — the three-factor (level /
--  slope / curvature) principal-component decomposition of the ChinaBond
--  treasury yield curve, one row per trading day: the cumulative factor
--  scores, each factor's explained share of the daily yield-change
--  variance, and (sibling table) the day's loadings per tenor.
--
--    Table: analysis.debt_curve_pca
--    PK: (date) — unpartitioned (~250 rows/year; market_participation
--    precedent for small unpartitioned analysis tables)
--
--  POPULATION
--    analysis.debt_analytics (Python module). ALL INSERTs in Python.
--    Incremental by missing dates; --force truncates and regenerates.
--
--  SOURCES (read via database/sql_views/analysis/debt_analytics/
--  templates):
--      treasury — stats.debt_treasury, the nine bond tenors 1Y..30Y
--                 (1y 2y 3y 5y 7y 10y 15y 20y 30y). The sub-1Y money-
--                 market tenors and the 40Y / 50Y ultra-longs are left
--                 out: the PCA describes the bond curve.
--
--  METHOD (point-in-time — a row only uses data up to its own date)
--    1. Input = DAILY CHANGES of the nine yields (the Litterman-
--       Scheinkman risk decomposition; weekly sell-side studies use the
--       same three factors).
--    2. Each day's loadings = eigenvectors of the covariance of the
--       changes over an EXPANDING window from the curve's first date
--       through the row's date. The first 120 change days reuse the fit
--       estimated at day 120 (they are the same expanding window).
--    3. Labels: level = the first component (all loadings one sign,
--       made positive). slope = the remaining component most correlated
--       with a short-negative / long-positive ramp, sign fixed so the
--       30Y loading minus the 1Y loading is positive (steepening up).
--       curvature = the other one, sign fixed so the 2Y loading is
--       positive (belly up vs wings).
--    4. Each day's change is projected on that day's loadings; the
--       projections are restated as the factor's CONTRIBUTION to a named
--       market metric and CUMULATED from the curve's first date (base
--       0), so every score reads in yield units:
--         level     -> the change in the average of the nine yields
--         slope     -> the change in the 30Y−1Y spread
--         curvature -> the change in the 2Y−½(1Y+30Y) butterfly
--    5. var_share_* = the expanding-window eigenvalue shares of the
--       daily-change variance (%), labelled like the loadings.
--
--  READINGS
--    level down + slope up = bull steepening (牛陡); level up + slope
--    down = bear flattening (熊平); etc. On this curve the third factor
--    is a short-end butterfly (its largest loadings sit at 1Y / 2Y /
--    3Y), NOT a mid-curve 5Y-10Y hump. The top-3 share is the part of
--    the daily squared yield change the three factors reconstruct
--    (median ~90% on 2020-2026).
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The level, slope and curvature principal-component factors of the China treasury (CGB) yield curve per trading day — cumulative factor scores in yield units and each factor's share of the daily yield-change variance.
-- tags: debt, 债券, pca, principal component, 主成分, 主成分分析, level, 水平因子, slope, 斜率因子, steepener, 陡峭化, flattening, 平坦化, curvature, 曲度因子, butterfly, 蝶式, yield curve, 收益率曲线, term structure, 期限结构, 牛陡, 熊平, treasury, 国债


CREATE TABLE IF NOT EXISTS analysis.debt_curve_pca (
    date                DATE          NOT NULL,

    level               NUMERIC(12,6) NOT NULL,  -- cumulative level-factor score (avg-yield change), percentage points
    slope               NUMERIC(12,6) NOT NULL,  -- cumulative slope-factor score (30Y−1Y spread change), percentage points
    curvature           NUMERIC(12,6) NOT NULL,  -- cumulative curvature-factor score (2Y−½(1Y+30Y) change), percentage points

    var_share_level     NUMERIC(6,3)  NOT NULL,  -- % of daily-change variance explained by level
    var_share_slope     NUMERIC(6,3)  NOT NULL,  -- % explained by slope
    var_share_curvature NUMERIC(6,3)  NOT NULL,  -- % explained by curvature
    var_share_top3      NUMERIC(6,3)  NOT NULL,  -- the three summed

    CONSTRAINT pk_debt_curve_pca PRIMARY KEY (date)
);

COMMENT ON TABLE  analysis.debt_curve_pca IS 'Principal-component (level / slope / curvature) decomposition of the ChinaBond treasury yield curve (stats.debt_treasury, nine tenors 1Y..30Y), one row per trading day: cumulative factor scores since the curve''s first date (2020-01-02, base 0) and each factor''s share of the daily yield-change variance. Loadings are point-in-time (expanding window of the daily changes, no look-ahead); the day''s loadings per tenor are in analysis.debt_curve_pca_loadings. Built by analysis.debt_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_curve_pca.date                IS 'Trading date (one row per stats.debt_treasury date).';
COMMENT ON COLUMN analysis.debt_curve_pca.level               IS 'Cumulative LEVEL-factor score since the curve''s first date (base 0): the factor''s contribution to the change in the average of the nine yields, percentage points (x100 = bp). A parallel shift of the whole curve. Negative = the curve is lower than at 2020-01-02.';
COMMENT ON COLUMN analysis.debt_curve_pca.slope               IS 'Cumulative SLOPE-factor score since the first date: the factor''s contribution to the change in the 30Y−1Y spread, percentage points. Positive = steepening (长端相对短端上行), negative = flattening.';
COMMENT ON COLUMN analysis.debt_curve_pca.curvature           IS 'Cumulative CURVATURE-factor score since the first date: the factor''s contribution to the change in the 2Y−½(1Y+30Y) butterfly, percentage points. Positive = belly up relative to the wings. On this curve the factor is a short-end (1Y-3Y) butterfly.';
COMMENT ON COLUMN analysis.debt_curve_pca.var_share_level     IS 'Share of the daily yield-change variance (expanding-window covariance through the row''s date) explained by the level factor, %. ~75-77 over 2020-2026.';
COMMENT ON COLUMN analysis.debt_curve_pca.var_share_slope     IS 'Share of the daily yield-change variance explained by the slope factor, %. ~11-14 over 2020-2026.';
COMMENT ON COLUMN analysis.debt_curve_pca.var_share_curvature IS 'Share of the daily yield-change variance explained by the curvature factor, %. ~4-5 over 2020-2026.';
COMMENT ON COLUMN analysis.debt_curve_pca.var_share_top3      IS 'var_share_level + var_share_slope + var_share_curvature — the three-factor share of the daily yield-change variance, %. The remainder is tenor-specific noise.';
