-- ============================================================================
--  Debt Stock-Bond See-Saw (股债跷跷板) — one row per (index, trading day):
--  the same-day relation between the index's return and the ChinaBond
--  treasury yield's change: does the index see-saw against bonds (stocks
--  up → yields up → bond prices down), or move with them?
--
--    Table: analysis.debt_stock_bond_seesaw
--    PK: (code, date) — unpartitioned (every index code x up to ~1.7k
--    rows; debt_equity_premium precedent)
--  POPULATION
--    analysis.debt_analytics (Python module). Per project rule, ALL
--    INSERTs are in Python — no raw INSERT...SELECT SQL in this file.
--    Incremental by missing (code, date) keys; --force truncates and
--    regenerates.
--
--    RUN SCOPE — never a constant in the pipeline: the PASSED --codes
--    argument (_common.code_scope.CodeScope)
--      default (nightly)  EVERY index code — the sec_type's universe
--                         resolved at run time (since 2026-11-29,
--                         user-directed "the 10 indices are for test only,
--                         to do development, should include index of all";
--                         the 10 study indices before)
--      --codes test      the named TEST scope (the 10 study indices —
--                         test runs only)
--      --code CODE       the Stock-Bond See-Saw page's on-demand build
--                         button: ONE index — any index — with every row
--                         of the code upserted
--
--  SOURCES (read via database/sql_views/analysis/debt_analytics/
--  templates):
--      close    — stats.index_basic_stats.close — the run's code scope
--                 (every index code on the nightly run, the one requested
--                 index on an on-demand run).
--      treasury — stats.debt_treasury.cb_1y / cb_5y / cb_10y / cb_30y
--                 (ChinaBond CGB yields).
--
--  METRIC DEFINITIONS  (T = a tenor 1y / 5y / 10y / 30y; W = 20 / 60 / 120)
--    ret_pct          = 100 * (close / prev close − 1)        (%)
--    dy_T_bp          = 100 * (cb_T − prev cb_T)               (bp)
--                       both over the index's CONSECUTIVE ROWS of this
--                       table (the previous day the 10Y yield published).
--    corr_T_W         = Pearson corr of (ret_pct, dy_T_bp) over the
--                       trailing W rows, pairwise-complete, >= W/2 pairs.
--                       POSITIVE = the see-saw (stocks up → yields up);
--                       NEGATIVE = stocks and bonds rallying together.
--                       The 1Y end sits near 0 (policy-anchored); the
--                       long end carries the relation.
--    beta_T_W         = cov / var(ret_pct) over the same window — the
--                       yield change in bp per 1% of index return.
--    corr_T_1260       = corr over the TRAILING 1260-row (5y lookback cap,
--                       2026-12-15; was EXPANDING since the first row) window
--                       ending at the date,
--                       >= 630 pairs (the trailing-5y reading).
--    ytd_corr_T       = corr inside the calendar year through the row
--                       (reset every January), >= 20 pairs. A year's
--                       LAST row carries its full-year value; the current
--                       year's is year-to-date.
--
--    Every column is point-in-time — a row only reads rows up to its own
--    date. Rows exist only where the index close and the 10Y yield are
--    both published (inner join on date; cb_10y NOT NULL). The rolling /
--    rolling columns count ROWS of this table per index, so an index
--    whose history starts late starts its own history at its first row.
--    Lead/lag is deliberately absent: the 2026-11-29 study found the
--    same-day pair to be the correlation peak, with no ±5-session edge.
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The stock-bond see-saw (股债跷跷板) per index per trading day — the same-day relation between the index's return and the China treasury yield's change: rolling correlations and betas over 20 / 60 / 120 sessions at 1Y / 5Y / 10Y / 30Y, plus the 5y cap window's and the year-to-date correlations.
-- tags: debt, 债券, stock bond seesaw, 股债跷跷板, stock bond correlation, 股债相关性, correlation, 相关性, beta, regression slope, 回归系数, risk appetite, 风险偏好, regime, treasury yield, 国债收益率, index return, 指数涨跌幅, asset allocation, 大类资产配置


CREATE TABLE IF NOT EXISTS analysis.debt_stock_bond_seesaw (
    code                      TEXT          NOT NULL,  -- index code (stats.index_identity.code)
    date                      DATE          NOT NULL,

    close                     NUMERIC(18,4) NOT NULL,  -- index close (stats.index_basic_stats.close)
    cb_1y                     NUMERIC(8,4),            -- 1Y CGB yield, %
    cb_5y                     NUMERIC(8,4),            -- 5Y CGB yield, %
    cb_10y                    NUMERIC(8,4)  NOT NULL,  -- 10Y CGB yield, % (the row's anchor tenor)
    cb_30y                    NUMERIC(8,4),            -- 30Y CGB yield, %
    ret_pct                   NUMERIC(10,6),           -- index return vs the previous row, %
    dy_1y_bp                  NUMERIC(10,6),           -- 1Y yield change vs the previous row, bp
    dy_5y_bp                  NUMERIC(10,6),           -- 5Y yield change, bp
    dy_10y_bp                 NUMERIC(10,6),           -- 10Y yield change, bp
    dy_30y_bp                 NUMERIC(10,6),           -- 30Y yield change, bp

    -- rolling corr(ret_pct, dy_T_bp) over the trailing W rows (>= W/2 pairs)
    corr_1y_20                NUMERIC(8,6),
    corr_1y_60                NUMERIC(8,6),
    corr_1y_120               NUMERIC(8,6),
    corr_5y_20                NUMERIC(8,6),
    corr_5y_60                NUMERIC(8,6),
    corr_5y_120               NUMERIC(8,6),
    corr_10y_20               NUMERIC(8,6),
    corr_10y_60               NUMERIC(8,6),
    corr_10y_120              NUMERIC(8,6),
    corr_30y_20               NUMERIC(8,6),
    corr_30y_60               NUMERIC(8,6),
    corr_30y_120              NUMERIC(8,6),

    -- rolling beta: bp of yield change per 1% of index return, same windows
    beta_1y_20                NUMERIC(10,6),
    beta_1y_60                NUMERIC(10,6),
    beta_1y_120               NUMERIC(10,6),
    beta_5y_20                NUMERIC(10,6),
    beta_5y_60                NUMERIC(10,6),
    beta_5y_120               NUMERIC(10,6),
    beta_10y_20               NUMERIC(10,6),
    beta_10y_60               NUMERIC(10,6),
    beta_10y_120              NUMERIC(10,6),
    beta_30y_20               NUMERIC(10,6),
    beta_30y_60               NUMERIC(10,6),
    beta_30y_120              NUMERIC(10,6),

    -- the 5y cap window's corr (trailing 1260 rows, >= 630 pairs)
    corr_1y_1260               NUMERIC(8,6),
    corr_5y_1260               NUMERIC(8,6),
    corr_10y_1260              NUMERIC(8,6),
    corr_30y_1260              NUMERIC(8,6),

    -- corr inside the calendar year through the row (>= 20 pairs)
    ytd_corr_1y               NUMERIC(8,6),
    ytd_corr_5y               NUMERIC(8,6),
    ytd_corr_10y              NUMERIC(8,6),
    ytd_corr_30y              NUMERIC(8,6),

    CONSTRAINT pk_debt_stock_bond_seesaw PRIMARY KEY (code, date)
);

CREATE INDEX IF NOT EXISTS idx_debt_stock_bond_seesaw_date
    ON analysis.debt_stock_bond_seesaw (date);

COMMENT ON TABLE  analysis.debt_stock_bond_seesaw IS 'Stock-bond see-saw (股债跷跷板) per index per trading day: the same-day relation between the index return and the ChinaBond treasury yield change (1Y / 5Y / 10Y / 30Y) — rolling Pearson correlations and regression betas over the trailing 20 / 60 / 120 rows, the correlation over the trailing 1260-row (5y lookback cap) window, and the calendar-year (year-to-date) correlation. POSITIVE correlation = the see-saw (stocks up → yields up → bonds down); NEGATIVE = stocks and bonds rallying together. Built nightly for every index code (the pipeline''s passed --codes scope, the sec_type''s universe — the 10 study indices before 2026-11-29); --code builds one index on demand from the Stock-Bond See-Saw page. Built by analysis.debt_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.code       IS 'Index code (stats.index_identity.code) — any index of the nightly run''s scope (every index code since 2026-11-29) or one built on demand (--code).';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.date       IS 'Trading date (one row per index per day where both the index close and the 10Y CGB yield are published).';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.close      IS 'Index close on the date (stats.index_basic_stats.close).';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.cb_1y      IS '1Y CGB yield on the date (stats.debt_treasury.cb_1y), %.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.cb_5y      IS '5Y CGB yield on the date (stats.debt_treasury.cb_5y), %.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.cb_10y     IS '10Y CGB yield on the date (stats.debt_treasury.cb_10y), % — the anchor tenor: a row exists only where it is published.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.cb_30y     IS '30Y CGB yield on the date (stats.debt_treasury.cb_30y), %.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.ret_pct    IS 'Index return vs the index''s previous row of this table: 100 * (close / prev close − 1), %. NULL on an index''s first row.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.dy_1y_bp   IS '1Y CGB yield change vs the previous row of this table, bp. NULL on an index''s first row.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.dy_5y_bp   IS '5Y CGB yield change vs the previous row of this table, bp. NULL on an index''s first row.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.dy_10y_bp  IS '10Y CGB yield change vs the previous row of this table, bp. NULL on an index''s first row.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.dy_30y_bp  IS '30Y CGB yield change vs the previous row of this table, bp. NULL on an index''s first row.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_1y_20   IS 'Rolling Pearson corr of (ret_pct, dy_1y_bp) over the trailing 20 rows, pairwise-complete, >= 10 pairs. POSITIVE = see-saw (stocks up → yields up); NEGATIVE = stocks and bonds up together.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_1y_60   IS 'Rolling Pearson corr of (ret_pct, dy_1y_bp) over the trailing 60 rows, pairwise-complete, >= 30 pairs (the study''s headline window).';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_1y_120  IS 'Rolling Pearson corr of (ret_pct, dy_1y_bp) over the trailing 120 rows, pairwise-complete, >= 60 pairs.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_5y_20   IS 'Rolling Pearson corr of (ret_pct, dy_5y_bp) over the trailing 20 rows, pairwise-complete, >= 10 pairs.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_5y_60   IS 'Rolling Pearson corr of (ret_pct, dy_5y_bp) over the trailing 60 rows, pairwise-complete, >= 30 pairs.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_5y_120  IS 'Rolling Pearson corr of (ret_pct, dy_5y_bp) over the trailing 120 rows, pairwise-complete, >= 60 pairs.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_10y_20  IS 'Rolling Pearson corr of (ret_pct, dy_10y_bp) over the trailing 20 rows, pairwise-complete, >= 10 pairs — the headline tenor, short window.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_10y_60  IS 'Rolling Pearson corr of (ret_pct, dy_10y_bp) over the trailing 60 rows, pairwise-complete, >= 30 pairs — THE see-saw gauge (the study''s headline reading).';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_10y_120 IS 'Rolling Pearson corr of (ret_pct, dy_10y_bp) over the trailing 120 rows, pairwise-complete, >= 60 pairs.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_30y_20  IS 'Rolling Pearson corr of (ret_pct, dy_30y_bp) over the trailing 20 rows, pairwise-complete, >= 10 pairs — the long end, where the relation is strongest.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_30y_60  IS 'Rolling Pearson corr of (ret_pct, dy_30y_bp) over the trailing 60 rows, pairwise-complete, >= 30 pairs.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_30y_120 IS 'Rolling Pearson corr of (ret_pct, dy_30y_bp) over the trailing 120 rows, pairwise-complete, >= 60 pairs.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_1y_20   IS 'Rolling regression slope of dy_1y_bp on ret_pct over the trailing 20 rows: bp of 1Y yield change per 1% of index return (same pairs as corr_1y_20).';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_1y_60   IS 'Rolling regression slope of dy_1y_bp on ret_pct over the trailing 60 rows: bp of 1Y yield change per 1% of index return.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_1y_120  IS 'Rolling regression slope of dy_1y_bp on ret_pct over the trailing 120 rows: bp of 1Y yield change per 1% of index return.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_5y_20   IS 'Rolling regression slope of dy_5y_bp on ret_pct over the trailing 20 rows: bp of 5Y yield change per 1% of index return.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_5y_60   IS 'Rolling regression slope of dy_5y_bp on ret_pct over the trailing 60 rows: bp of 5Y yield change per 1% of index return.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_5y_120  IS 'Rolling regression slope of dy_5y_bp on ret_pct over the trailing 120 rows: bp of 5Y yield change per 1% of index return.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_10y_20  IS 'Rolling regression slope of dy_10y_bp on ret_pct over the trailing 20 rows: bp of 10Y yield change per 1% of index return.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_10y_60  IS 'Rolling regression slope of dy_10y_bp on ret_pct over the trailing 60 rows: bp of 10Y yield change per 1% of index return — the headline sensitivity.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_10y_120 IS 'Rolling regression slope of dy_10y_bp on ret_pct over the trailing 120 rows: bp of 10Y yield change per 1% of index return.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_30y_20  IS 'Rolling regression slope of dy_30y_bp on ret_pct over the trailing 20 rows: bp of 30Y yield change per 1% of index return.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_30y_60  IS 'Rolling regression slope of dy_30y_bp on ret_pct over the trailing 60 rows: bp of 30Y yield change per 1% of index return.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.beta_30y_120 IS 'Rolling regression slope of dy_30y_bp on ret_pct over the trailing 120 rows: bp of 30Y yield change per 1% of index return.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_1y_1260  IS 'Pearson corr of (ret_pct, dy_1y_bp) over the trailing 1260 rows (5y lookback cap, 2026-12-15) ending at the date, >= 630 pairs — the "since 2020" reading in point-in-time form.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_5y_1260  IS 'Pearson corr of (ret_pct, dy_5y_bp) over the trailing 1260 rows (5y lookback cap, 2026-12-15) ending at the date, >= 630 pairs.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_10y_1260 IS 'Pearson corr of (ret_pct, dy_10y_bp) over the trailing 1260 rows (5y lookback cap, 2026-12-15) ending at the date, >= 630 pairs — the full-sample headline (+0.21 for 上证指数 at the 2026-11-29 study; it drifts as history extends).';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.corr_30y_1260 IS 'Pearson corr of (ret_pct, dy_30y_bp) over the trailing 1260 rows (5y lookback cap, 2026-12-15) ending at the date, >= 630 pairs.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.ytd_corr_1y  IS 'Pearson corr of (ret_pct, dy_1y_bp) inside the CALENDAR YEAR through the date (reset every January), >= 20 pairs. A year''s last row carries its full-year value; the current year''s is year-to-date.';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.ytd_corr_5y  IS 'Pearson corr of (ret_pct, dy_5y_bp) inside the calendar year through the date, >= 20 pairs (a year''s last row = the full-year value).';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.ytd_corr_10y IS 'Pearson corr of (ret_pct, dy_10y_bp) inside the calendar year through the date, >= 20 pairs (a year''s last row = the full-year value) — the per-year regime reading (strong in 2020 / 2023-2025, near zero in 2021-22 and 2026 YTD for the study indices).';
COMMENT ON COLUMN analysis.debt_stock_bond_seesaw.ytd_corr_30y IS 'Pearson corr of (ret_pct, dy_30y_bp) inside the calendar year through the date, >= 20 pairs (a year''s last row = the full-year value).';
