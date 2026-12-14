-- ============================================================================
--  Valuation CURVES substrate — per-(sec_type, code, date, valuation_type)
--  a security's valuation level + its own-history trailing percentile
--  rank.
--  Table: analysis_signals.valuation
--    PK: (code, sec_type, date, valuation_type)
--
--  The Analysis Signals "Valuation" page's substrate (2026-12-06; migrated
--  from analysis schema 2026-12-08). Every
--  valuation RULE reads its VALUATION CURVE off this table: a rule is a
--  (valuation_type, valuation_sub_type) pair in analysis_signals.valuation_rules
--  and its document names the column its curve reads (curve.source:
--  value | pct_rank). ONE RULE = ONE CURVE — a type with several rules
--  draws several curves. The page is modelled on Short-Term Movs: the
--  rules sit ABOVE the chart, the performance history BELOW it.
--
--  sec_type ∈ the label_dim 'sec_type' domain:
--    0 etf / 1 index / 2 stock / 3 industry  — valuation types 0 (pe)
--                                              + 3 (pe_ratio) + 4
--                                              (equity_bond_premium);
--    4 debt — the ChinaBond curve x tenor series (code '<curve>_<tenor>',
--    'cgb_10y' shape), valuation types 1 + 2 + 5 (bond_equity_premium).
--
--  VALUATION TYPES (static.label_dim domain 'valuation_type'):
--    0 pe               — raw PE (no smoothing), source = analysis.pe
--                         (index stats.index_valuation.pe / etf
--                         stats.etf_basic_stats.pe / stock
--                         stats.stock_basic_stats.pe / industry
--                         stats.industry_basic_stats.mean_pe — the same
--                         sources analysis.pe_and_dividends consolidates).
--                         HIGH pe = expensive.
--    3 pe_ratio         — PE RATIO vs benchmark, source = analysis.pe_ratio
--                         (2026-12-07; the security's raw PE over the SSE
--                         Composite 000001's raw PE on the same date,
--                         built by analysis.pe_and_dividends' pe stage —
--                         IMPORTED verbatim, never re-derived here).
--                         > 1 = richer than the broad market, < 1 =
--                         cheaper; rows exist only on the benchmark's PE
--                         dates (its weekly CSIndex cadence), so the
--                         series is weekly-cadenced. HIGH ratio =
--                         expensive vs the benchmark.
--    4 equity_bond_premium — the EQUITY-BOND PREMIUM (股债性价比,
--                         2026-12-07), source = analysis.pe INNER JOIN
--                         stats.debt_treasury's cb_10y (the debt-analytics
--                         equity-premium step's risk-free leg,
--                         erp_benchmark): earnings yield (100 / PE) minus
--                         the 10Y CGB yield, basis points — the sell-side
--                         股债收益差. HIGH = equities cheap vs bonds (the
--                         rule's cheap side); LOW / negative = bonds
--                         favored. Rows exist where BOTH legs publish
--                         (the treasury leg gates the curve's start).
--    1 spread_treasury  — credit yield MINUS the same-tenor treasury
--                         yield, basis points (stats.debt_credit_curve.
--                         spread_pct x 100, built by builds.bond).
--                         cgb itself has NO rows (spread to its own
--                         curve is degenerate). HIGH = WIDE spread
--                         = the bond cheap (the rule's cheap side).
--    2 spread_policy    — series yield MINUS the OMO policy step rate
--                         (P: the 7D reverse-repo rate carried forward
--                         at most 62 days; from 2026-11-02 the daily
--                         overnight 1.25% feeds the same observations —
--                         the PolicyBoundStep semantics), basis points.
--                         HIGH = yield stretched vs policy.
--    5 bond_equity_premium — the REVERSE premium (债股性价比,
--                         2026-12-07): the series' raw yield MINUS the
--                         SSE Composite's (000001) earnings yield
--                         (100 / its analysis.pe PE), basis points — the
--                         equity-bond premium read from the bond's side.
--                         HIGH = the bond cheap vs equities (the rule's
--                         cheap side). Rows exist where BOTH the yield
--                         and the benchmark PE publish.
--
--  ROW EXISTENCE — a row exists wherever the LEVEL is defined (the
--  source's own admission: analysis.pe / analysis.pe_ratio store only
--  strictly-positive PEs, and a pe_ratio row needs the benchmark leg
--  too; the type-4 premium needs the treasury leg, the type-5 premium
--  the benchmark PE). pct_rank is NULL inside the trailing window's
--  warm-up head —
--  the first min_obs observations of a series, where no rank exists yet:
--  a young security's level curve is complete from its first published
--  level. pct_rank is the metric's percentile rank INSIDE ITS OWN
--  TRAILING WINDOW, inclusive (pandas rolling-rank semantics), 0..1:
--    equity (types 0/3/4): trailing 756 rows, min 252 observed;
--    debt   (types 1/2/5): trailing 504 rows, min 404 observed — the
--    policy-bound calibration. Trailing windows are immutable for past
--    rows, so incremental runs only append.
--  READERS of pct_rank: the Signals Valuation page's % read (the
--  chart's default — where the valuation sits against its own history)
--  and the evaluation's two SIDES (analysis_signals.valuation_performance: the
--  outer zone_frac of the rank at the rule's cheap end = cheap, at the
--  other end = expensive).
--
--  POPULATION: analysis.analysis_signals.valuation (Python module; all
--  INSERTs in Python per project rule). Built AFTER
--  analysis.pe_and_dividends in the analysis_daily chain (its equity
--  source; the debt sources stats.debt_credit_curve / stats.debt_treasury
--  / stats.debt_omo are builds_daily products).
--
--  Register in analysis.analysis_identity (name='valuation').
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis_signals.valuation
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each security's daily valuation level — the raw price-to-earnings ratio and the PE ratio against the SSE Composite benchmark for equity scopes, the equity-bond premium (the earnings yield over the 10Y China treasury yield, 股债性价比), and for the ChinaBond debt curves the yield spreads to the treasury curve and to the OMO policy rate plus the reverse premium (the bond yield over the SSE Composite's earnings yield, 债股性价比) — each with its own-history trailing percentile rank: the valuation curves the valuation rules read.
-- tags: valuation, 估值, pe, 市盈率, pe ratio, 相对市盈率, relative valuation, 相对估值, benchmark, 基准, valuation curve, 估值曲线, spread, 利差, credit spread, 信用利差, policy rate spread, 政策利差, equity bond premium, 股债性价比, 股债收益差, risk premium, 风险溢价, earnings yield, 盈利收益率, bond equity premium, 债股性价比, 10y treasury, 10年国债, asset allocation, 大类资产配置, percentile, 百分位, own-history rank, 历史分位

CREATE TABLE IF NOT EXISTS analysis_signals.valuation (
    sec_type        SMALLINT         NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry 4=debt
    code            TEXT             NOT NULL,  -- equity: sec code as in analysis.pe; debt: '<curve>_<tenor>' series code
    date            DATE             NOT NULL,
    valuation_type  SMALLINT         NOT NULL,  -- label code (static.label_dim 'valuation_type'): 0=pe 1=spread_treasury 2=spread_policy 3=pe_ratio 4=equity_bond_premium 5=bond_equity_premium

    -- The rule's valuation CURVE reads one of the two levels below.
    -- Raw level: pe (ratio) for type 0, pe_ratio (ratio vs benchmark)
    -- for type 3; basis points for the debt spreads (types 1/2) and
    -- premiums (types 4/5). NOT NULL — a row exists wherever the level
    -- is defined.
    value           DOUBLE PRECISION NOT NULL,
    pct_rank        DOUBLE PRECISION,           -- 0..1, own-history trailing window (see banner); NULL inside the warm-up head

    CONSTRAINT pk_valuation PRIMARY KEY (code, sec_type, date, valuation_type),
    CONSTRAINT chk_valuation_sec_type
        CHECK (sec_type IN (0, 1, 2, 3, 4))
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis_signals', 'valuation', 16);

CREATE INDEX IF NOT EXISTS idx_valuation_sec_type_date
    ON analysis_signals.valuation (sec_type, date);
CREATE INDEX IF NOT EXISTS idx_valuation_date
    ON analysis_signals.valuation (date);

COMMENT ON TABLE  analysis_signals.valuation      IS 'Per-(sec_type, code, date, valuation_type) security valuation level + own-history trailing percentile rank (0..1; NULL in the warm-up head) — the Analysis Signals Valuation page''s curve substrate (2026-12-06; migrated to analysis_signals 2026-12-08): every valuation rule (analysis_signals.valuation_rules, key valuation_type + valuation_sub_type) reads its valuation curve off this table. Equity scopes (etf/index/stock/industry) carry valuation type 0 pe from analysis.pe, type 3 pe_ratio vs the SSE Composite (analysis.pe_ratio, weekly-cadenced by the benchmark leg), and type 4 equity_bond_premium; debt curves carry types 1 spread_treasury (credit minus same-tenor treasury, bp; no cgb rows), 2 spread_policy (yield minus the OMO policy step, bp), and 5 bond_equity_premium. A row exists wherever the level is defined. pct_rank: equity trailing 756/min 252; debt trailing 504/min 404 (the policy-bound calibration). Built by analysis.analysis_signals.valuation; all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis_signals.valuation.sec_type       IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf, 1 = index, 2 = stock, 3 = industry, 4 = debt (the ChinaBond curve x tenor series, code ''<curve>_<tenor>'' e.g. cgb_10y — NOT a security class).';
COMMENT ON COLUMN analysis_signals.valuation.code           IS 'Equity: security code exactly as analysis.pe carries it (bare index/ETF code, suffixed stock ticker, industry_id). Debt: the curve x tenor series code ''<curve>_<tenor>'' (credit_curve label + bond_tenor label, e.g. ncd_aaa_1y, cgb_10y).';
COMMENT ON COLUMN analysis_signals.valuation.date           IS 'Trading date.';
COMMENT ON COLUMN analysis_signals.valuation.valuation_type IS 'The VALUATION TYPE as its static.label_dim (''valuation_type'' domain) SMALLINT code — WHICH valuation measure the curve reads: 0 = pe (raw PE; equity scopes), 3 = pe_ratio (the PE ratio vs the SSE Composite 000001 — raw PE over benchmark raw PE; equity scopes; imported verbatim from analysis.pe_ratio), 4 = equity_bond_premium (earnings yield 100/PE minus 10Y CGB yield, bp), 1 = spread_treasury (credit yield minus same-tenor treasury yield, bp; cgb has no rows), 2 = spread_policy (yield minus the OMO policy step rate P — 7D reverse repo carried forward <= 62d, then the daily overnight 1.25% from 2026-11-02; bp), 5 = bond_equity_premium (series yield minus SSE Composite earnings yield, bp). The Signals Valuation page''s type pick.';
COMMENT ON COLUMN analysis_signals.valuation.value           IS 'The raw valuation level — the level rule''s valuation curve: PE (ratio, no smoothing) for type 0; the PE ratio vs benchmark (ratio, > 1 richer / < 1 cheaper than the SSE Composite) for type 3; basis points for types 1/2/4/5. HIGH = expensive for PE / pe_ratio; HIGH = cheap for spreads and premiums. NOT NULL — a row exists wherever the level is defined.';
COMMENT ON COLUMN analysis_signals.valuation.pct_rank       IS 'The level''s percentile rank inside its own trailing window, inclusive rolling-rank semantics, 0..1; NULL inside the warm-up head (fewer than min_obs observations). Equity: trailing 756 rows, min 252 observed. Debt: trailing 504 rows, min 404 observed. Read by the page''s % chart read (its default) and by the evaluation''s two sides (analysis_signals.valuation_performance: the outer zone_frac of the rank at the rule''s cheap end = cheap, at the other end = expensive); a rule whose own curve reads the rank names pct_rank as its curve.source. Trailing windows are immutable for past rows — incremental runs append only.';
