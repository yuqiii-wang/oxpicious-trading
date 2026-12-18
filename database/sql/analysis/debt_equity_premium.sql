-- ============================================================================
--  Debt Equity Premium (股债性价比 / ERP) — one row per (index, trading
--  day): the index's earnings yield against the 10Y ChinaBond treasury
--  yield, with the rolling z-score channel and the own-history percentile
--  rank the sell-side reads it against.
--
--    Table: analysis.debt_equity_premium
--    PK: (code, date) — unpartitioned (every index code x up to ~1.7k
--    rows; market_participation precedent for small unpartitioned analysis tables)
--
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
--      --code CODE       the Equity-Bond Premium page's on-demand build
--                         button: ONE index — any index — with every row
--                         of the code upserted
--
--  SOURCES (read via database/sql_views/analysis/debt_analytics/
--  templates):
--      pe       — analysis.pe (sec_type = index), PE > 0 — the run's code scope
--                 (every index code on the nightly run, the one requested
--                 index on an on-demand run).
--      treasury — stats.debt_treasury.cb_10y (ChinaBond 10Y CGB yield).
--
--  METRIC DEFINITIONS
--    earnings_yield   = 100 / pe                      (% per year)
--    erp              = earnings_yield − cb_10y       (percentage points)
--                       HIGH = equities cheap vs bonds (股债性价比高),
--                       LOW / negative = bonds favored.
--    erp_mean_756     = rolling mean of erp over the trailing 756 rows
--                       (3 x 252 trading days), >= 250 obs.
--    erp_std_756      = rolling sample std (ddof = 1), same window.
--    erp_z_756        = (erp − erp_mean_756) / erp_std_756; the ±1 / ±2
--                       channel lines are mean ± k * std (drawn by the
--                       UI from the two stored columns).
--    erp_pct_rank     = percentile rank of erp within the index's own
--                       TRAILING 1260-row (5y lookback cap, 2026-12-15;
--                       was EXPANDING over the whole history) window
--                       ending at the row, today's included (0..1),
--                       >= 250 obs in the window. The "历史分位" reading.
--
--    Rows exist only where both the PE and the 10Y yield are published
--    (inner join on date). The rolling columns count ROWS
--    of this table per index, so an index whose PE starts late (the
--    thematic study indices) starts its own history at its first row.
--  ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The equity-bond risk premium (股债性价比) per index per trading day — the index earnings yield over the 10Y China treasury yield, with its rolling 3-year z-score channel and its own-history trailing-5y percentile rank.
-- tags: debt, 债券, equity bond premium, 股债性价比, 股债收益差, erp, risk premium, 风险溢价, earnings yield, 盈利收益率, pe, valuation, 估值, 10y treasury, 10年国债, asset allocation, 大类资产配置, stock bond seesaw, 股债跷跷板


CREATE TABLE IF NOT EXISTS analysis.debt_equity_premium (
    code                      TEXT          NOT NULL,  -- index code (stats.index_identity.code)
    date                      DATE          NOT NULL,

    pe                        NUMERIC(14,6) NOT NULL,  -- index PE (static, as published)
    earnings_yield            NUMERIC(10,6) NOT NULL,  -- 100 / pe, % per year
    cb_10y                    NUMERIC(8,4)  NOT NULL,  -- 10Y CGB yield (stats.debt_treasury.cb_10y), %
    erp                       NUMERIC(10,6) NOT NULL,  -- earnings_yield − cb_10y, percentage points

    erp_mean_756              NUMERIC(10,6),           -- rolling mean of erp, trailing 756 rows
    erp_std_756               NUMERIC(10,6),           -- rolling sample std of erp, trailing 756 rows
    erp_z_756                 NUMERIC(10,6),           -- (erp − mean) / std
    erp_pct_rank              NUMERIC(10,6),           -- trailing-1260-row (5y cap) percentile rank of erp (0..1)

    CONSTRAINT pk_debt_equity_premium PRIMARY KEY (code, date)
);

CREATE INDEX IF NOT EXISTS idx_debt_equity_premium_date
    ON analysis.debt_equity_premium (date);

COMMENT ON TABLE  analysis.debt_equity_premium IS 'Equity-bond risk premium (股债性价比 / 股债收益差) per index per trading day: the index earnings yield (100 / PE) minus the 10Y ChinaBond treasury yield, with the rolling 3-year (756-row) mean / std z-score channel and the trailing-5y (1260-row, the 2026-12-15 lookback cap) own-history percentile rank. Built nightly for every index code (the pipeline''s passed --codes scope, the sec_type''s universe — the 10 study indices before 2026-11-29); --code builds one index on demand from the Equity-Bond Premium page. Built by analysis.debt_analytics; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.debt_equity_premium.code           IS 'Index code (stats.index_identity.code) — any index of the nightly run''s scope (every index code since 2026-11-29) or one built on demand (--code).';
COMMENT ON COLUMN analysis.debt_equity_premium.date           IS 'Trading date (one row per index per day where both the PE and the 10Y CGB yield are published).';
COMMENT ON COLUMN analysis.debt_equity_premium.pe             IS 'Index PE (static, as published — analysis.pe, sec_type = index).';
COMMENT ON COLUMN analysis.debt_equity_premium.earnings_yield IS 'Earnings yield = 100 / pe, % per year.';
COMMENT ON COLUMN analysis.debt_equity_premium.cb_10y         IS '10Y CGB yield on the date (stats.debt_treasury.cb_10y), %.';
COMMENT ON COLUMN analysis.debt_equity_premium.erp            IS 'Equity risk premium = earnings_yield − cb_10y, percentage points. HIGH = equities cheap relative to bonds (股债性价比高); LOW / negative = bonds favored. The textbook sell-side 股债收益差.';
COMMENT ON COLUMN analysis.debt_equity_premium.erp_mean_756   IS 'Rolling mean of erp over the trailing 756 rows (3 x 252 trading days), >= 250 non-NULL obs. The center line of the ±1σ / ±2σ mean-reversion channel.';
COMMENT ON COLUMN analysis.debt_equity_premium.erp_std_756    IS 'Rolling sample std (ddof = 1) of erp over the trailing 756 rows, >= 250 obs. Channel lines = erp_mean_756 ± k * erp_std_756.';
COMMENT ON COLUMN analysis.debt_equity_premium.erp_z_756      IS '(erp − erp_mean_756) / erp_std_756 — z-score of the premium inside its rolling 3-year channel. Above +1σ: equities historically cheap vs bonds; below −1σ: bonds favored.';
COMMENT ON COLUMN analysis.debt_equity_premium.erp_pct_rank   IS 'Percentile rank of erp within the index''s own TRAILING 1260-row window (5y lookback cap, 2026-12-15; was EXPANDING over the whole history): share of the window''s observations (today''s included) that are <= today''s (0..1), >= 250 obs in the window. The 历史分位 reading — 1 = the cheapest-vs-bonds print of the trailing 5y.';
