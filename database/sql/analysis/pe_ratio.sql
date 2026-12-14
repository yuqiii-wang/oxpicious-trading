-- ============================================================================
--  PE Ratio vs benchmark — per-(sec_type, code, date) ratio of a security's
--  RAW PE (analysis.pe.pe) to the SSE Composite's (000001) RAW PE on the
--  same date, computed by analysis.pe_and_dividends' pe stage (the
--  pe_ratio internal step, pe/ratio.py — the pct_bands / pct_streaks
--  sibling).
--
--    benchmark_code / benchmark_sec_type — the benchmark every ratio
--    divides by, stored per row with its DDL DEFAULT ('000001' / 1 =
--    index) as the table's business definition (the benchmark_market
--    DEFAULT precedent of analysis.pair_pct_change_ratios). A row exists
--    only where BOTH legs carry a strictly positive pe on the date —
--    days the benchmark has no pe row (its own weekly CSIndex cadence)
--    yield NO ratio row for any security.
--
--    pe_ratio — the ratio itself: pe(code, date) / pe(benchmark, date).
--    > 1 = the security is valued RICHER than the SSE Composite on that
--    date; < 1 = cheaper. Scale-free (a 30x-vs-15x market and a
--    15x-vs-7.5x market both read 2.0), so it compares relative
--    valuation LEVELS across securities whose raw PE magnitudes differ
--    (an ETF vs a stock vs an industry composite).
--
--  POPULATION: analysis.pe_and_dividends (Python module; per project
--  rule ALL INSERTs are in Python — no raw INSERT...SELECT in this
--  file). Incremental by the (sec_type, code, date) PK — past ratios are
--  historical facts and never re-written; --force purges the sec_type
--  scope. Rides the pe stage, so index/industry rows trail the daily
--  frontier by the same weekly CSIndex cadence as analysis.pe itself.
--
--  Register in analysis.analysis_identity (name='pe_ratio').
-- ============================================================================

-- ----------------------------------------------------------------------------
--  Table: analysis.pe_ratio  (daily PE ratio vs benchmark)
-- ----------------------------------------------------------------------------
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each security's daily PE ratio against the SSE Composite index (000001), measuring relative valuation versus the broad market.
-- tags: pe ratio, 相对市盈率, relative valuation, 相对估值, SSE Composite, 上证指数, benchmark, 基准, valuation, 估值

CREATE TABLE IF NOT EXISTS analysis.pe_ratio (
    sec_type        SMALLINT         NOT NULL,  -- label code (static.label_dim 'sec_type'): 0=etf 1=index 2=stock 3=industry
    code            TEXT         NOT NULL,
    date            DATE         NOT NULL,

    -- The benchmark the ratio divides by (the table's business
    -- definition — one benchmark today; the columns exist so a second
    -- benchmark needs no schema change). Written by the DB DEFAULTs —
    -- the Python writer inserts only (sec_type, code, date, pe_ratio).
    benchmark_code       TEXT     NOT NULL DEFAULT '000001',
    benchmark_sec_type   SMALLINT NOT NULL DEFAULT 1,  -- label code (static.label_dim 'sec_type'): 1=index

    -- pe(code, date) / pe(benchmark_code, date) — both legs RAW
    -- analysis.pe values (strictly positive by clean_pe construction).
    pe_ratio        NUMERIC(12,6) NOT NULL,

    CONSTRAINT pk_pe_ratio PRIMARY KEY (code, sec_type, date),
    CONSTRAINT chk_pe_ratio_sec_type
        CHECK (sec_type IN (0, 1, 2, 3))  -- label codes: 0=etf 1=index 2=stock 3=industry
) PARTITION BY HASH (code);

SELECT public.create_hash_partitions('analysis', 'pe_ratio', 16);

CREATE INDEX IF NOT EXISTS idx_pe_ratio_date
    ON analysis.pe_ratio (date);
CREATE INDEX IF NOT EXISTS idx_pe_ratio_sec_type_date
    ON analysis.pe_ratio (sec_type, date);

-- Sec_type/code-led covering path for the valuation frontier reads
-- (2026-12-09, monitor.sql_audit): the valuation daily-check's pe_ratio
-- source arm (frontier per (sec_type, code)) and the pe_and_dividends
-- incremental missing-key planner read MAX(date) / (code, date) per
-- (sec_type, code) — through the code-led PK every row paid a heap
-- visit for the pe_ratio / date columns. This index carries date in the
-- key (DESC = the frontier is the first entry per code), so both reads
-- go index-only. The `pe_ratio IS NOT NULL` partial matches the
-- readers' own filter; pe_ratio is NOT NULL by this table's contract,
-- so the predicate indexes every row the table can hold.
CREATE INDEX IF NOT EXISTS idx_pe_ratio_sec_type_code_date_live
    ON analysis.pe_ratio (sec_type, code, date DESC)
WHERE pe_ratio IS NOT NULL;

COMMENT ON TABLE  analysis.pe_ratio IS 'Per-(code, sec_type, date) PE ratio of a security against its benchmark: pe(code, date) / pe(benchmark, date), both legs the RAW analysis.pe values. > 1 = valued richer than the benchmark (SSE Composite 000001) on that date; < 1 = cheaper; scale-free, so it compares relative valuation across securities of different raw-PE magnitude. Rows exist only where BOTH legs have a strictly positive pe on the date — benchmark-free days (the benchmark index''s weekly CSIndex cadence) yield no ratio row for any security. Built by analysis.pe_and_dividends (pe stage, the pe_ratio internal step); all INSERTs in Python per project rule.';
COMMENT ON COLUMN analysis.pe_ratio.sec_type IS 'Security type as its static.label_dim (''sec_type'' domain) SMALLINT code: 0 = etf (ETF), 1 = index (CSI-style index), 2 = stock (individual equity), 3 = industry (composite industry, code = stats.sec_classification.industry_id).';
COMMENT ON COLUMN analysis.pe_ratio.code     IS 'Security code (bare index code e.g. 000300; ETF bare e.g. 159001; stock ticker with exchange suffix e.g. 600008.SS; sec_type=3: industry_id e.g. BANKS).';
COMMENT ON COLUMN analysis.pe_ratio.date     IS 'Trading date.';
COMMENT ON COLUMN analysis.pe_ratio.benchmark_code IS 'The benchmark security code the ratio divides by (the table''s business definition; DDL DEFAULT ''000001'' — the SSE Composite). The Python writer inserts no value for this column: the DEFAULT fills it, so a future second benchmark needs no schema change.';
COMMENT ON COLUMN analysis.pe_ratio.benchmark_sec_type IS 'The benchmark code''s security type as its static.label_dim (''sec_type'' domain) SMALLINT code — DDL DEFAULT 1 (index). Filled by the DB DEFAULT, never written by the Python writer.';
COMMENT ON COLUMN analysis.pe_ratio.pe_ratio IS 'The ratio: pe(code, date) / pe(benchmark_code, date) from RAW analysis.pe legs (strictly positive by construction). > 1 richer than the benchmark, < 1 cheaper; scale-free (ratios of ratios), so it compares relative valuation LEVELS across securities whose raw PE magnitudes differ.';
