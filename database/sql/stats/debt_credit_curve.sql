
-- ----------------------------------------------------------------------------
-- Table: debt_credit_curve
--   ← ChinaBond credit-bond yield curves (中债信用债收益率曲线), LONG format:
--     one row per (date, curve, standard tenor)
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: ChinaBond credit-bond yield curves per curve and standard tenor each day — medium-term notes, LGFV bonds, bank tier-2 capital bonds and NCDs by rating, each with its spread over the treasury curve.
-- tags: debt, 债券, credit, 信用债, credit bond, yield curve, 收益率曲线, credit spread, 信用利差, 中短期票据, 城投债, 二级资本债, 同业存单, rates, 利率, 理财

CREATE TABLE IF NOT EXISTS stats.debt_credit_curve (
    date          DATE          NOT NULL,
    credit_curve  SMALLINT      NOT NULL,  -- label code (static.label_dim 'credit_curve')
    tenor         SMALLINT      NOT NULL,  -- label code (static.label_dim 'bond_tenor')
    yield_pct     NUMERIC(8,4),
    spread_pct    NUMERIC(8,4),

    CONSTRAINT pk_debt_credit_curve PRIMARY KEY (date, credit_curve, tenor),
    CONSTRAINT fk_debt_credit_curve_date FOREIGN KEY (date) REFERENCES stats.debt_calendar(date)
);

-- The series-extraction path (one curve x tenor over time) — the PK leads
-- with date, which only serves date-range scans.
CREATE INDEX IF NOT EXISTS idx_debt_credit_curve_curve_tenor_date
    ON stats.debt_credit_curve (credit_curve, tenor, date);

COMMENT ON TABLE  stats.debt_credit_curve IS 'ChinaBond (中债) CREDIT-bond yield curves, long format: one row per (trading date, curve, standard tenor). The credit side of stats.debt_treasury — what retail 理财 money mostly holds (credit bonds are the #1 理财 asset): 中短期票据 (mtn), 城投债 (lgbv), 商业银行二级资本债 (t2) and 商业银行同业存单 (ncd), three iconic grades each. Yields are the published ChinaBond yield curves (中债收益率曲线, 到期 = yield-to-maturity type) for each valuation day. Built by builds.bond from temps/chinabond/chinabond_bzqx_<credit_curve>_YYYY.csv (downloads.bond.chinabond).';
COMMENT ON COLUMN stats.debt_credit_curve.credit_curve IS 'WHICH ChinaBond credit-bond yield curve the row prices, as its static.label_dim (''credit_curve'' domain) SMALLINT code — 0 mtn_aaa, 1 mtn_aa_plus, 2 mtn_aa (中债中短期票据收益率曲线); 3 lgbv_aaa, 4 lgbv_aa_plus, 5 lgbv_aa_2 (中债城投债收益率曲线; AA(2) = ChinaBond''s second layer inside the AA grade — its weaker half); 6 t2_aaa_minus, 7 t2_aa_plus, 8 t2_aa (中债商业银行二级资本债收益率曲线); 9 ncd_aaa, 10 ncd_aa_plus, 11 ncd_aa (中债商业银行同业存单收益率曲线). Code order is semantic: family order, then rating high → low. Decode to strings only at the API boundary (data_viz label-codes).';
COMMENT ON COLUMN stats.debt_credit_curve.tenor IS 'The curve''s STANDARD tenor (标准期限) or composite mean bucket as its static.label_dim (''bond_tenor'' domain) SMALLINT code — standard tokens 0..31 (0d, 7d, 14d, 21d, 1m, 1.5m, 2m, 2.5m, 3m, 4m … 11m, 1y, 2y … 10y, 15y, 20y, 30y, 40y, 50y) in ascending maturity order, plus composite means 32 all (mean of all published standard tenors), 33 short (mean of <= 1y standard tenors, codes 0..17), and 34 long (mean of > 1y standard tenors, codes 18..31; absent for curves with no > 1y tenors such as NCDs). Each curve publishes a SUBSET — a missing (curve, tenor) row means that tenor is not published for the curve.';
COMMENT ON COLUMN stats.debt_credit_curve.yield_pct IS 'ChinaBond yield to maturity (%) of the curve at the tenor on the date (中债 到期收益率), or the arithmetic mean across the bucket''s published standard tenors for composite tenors 32 all / 33 short / 34 long. Never NULL: a curve with no value at a tenor has no row.';
COMMENT ON COLUMN stats.debt_credit_curve.spread_pct IS 'Credit spread: yield_pct minus the SAME-TENOR ChinaBond treasury yield (the stats.debt_treasury curve) on the same date, in PERCENTAGE POINTS (×100 = bp). NULL where the treasury curve publishes no standard tenor to pair (7d, 14d, 21d, 1.5m, 2.5m, 4m, 5m, 7m, 8m, 10m, 11m, 4y, 6y, 8y, 9y) — never interpolated. For composite tenors 32 all / 33 short / 34 long: arithmetic mean of the non-null same-tenor credit spreads inside that bucket (apples-to-apples, never maturity-mismatched). Computed in builds.bond from the same-day treasury source file, never by the API.';
