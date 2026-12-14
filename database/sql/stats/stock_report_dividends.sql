-- ============================================================================
--  Stock Report Dividends (报告分红) — dividend facts extracted from the
--  downloaded periodic-report markdown corpus
--  Source: builds/financial_report (DividendExtractor over the .md the
--    downloads tier produced beside each PDF —
--    downloads/stock/szse/reports → temps/szse_stock_reports/<code>/<code>_<TAG>.md
--    downloads/stock/sse/reports → temps/sse_stock_reports/<code>/<code>_<TAG>.md
--    (SSE side joined 2026-12-13; the listedinfo acw challenge is solved
--    in-process by the downloader), H1/FY only)
--
--  One row per (code, dividend_year, kind, seq): a dividend FACT a report
--  states about a distribution year — the proposed plan (kind 0 预案), the
--  implemented distribution's dates (kind 1 执行情况), or the report's
--  near-three-year cash-summary row (kind 2 年度汇总). Implemented events
--  also land in stats.stock_dividends from the structured SSE/SZSE
--  endpoints; THIS table holds what the reports uniquely state (plans,
--  ratios, aggregates) and keeps the implemented dates for provenance.
--
--  Notes:
--    • seq is the SOURCE REPORT's period ordinal (Q1=1, H1=2, Q3=3, FY=4),
--      not a per-year counter: same-report re-parses stay idempotent and
--      an H1 interim plan (seq=2) never collides with the FY plan (seq=4).
--      A newer report's restatement of the same (year, kind, seq)
--      overwrites the older row on upsert.
--    • amounts are in yuan (report native units), per-10-share values
--      kept verbatim as the reports state them (每10股派送人民币X元).
--    • "不派发现金红利，不送红股" statements produce NO row — absence of
--      a (code, year, 0) row reads as no plan stated.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each important stock's dividend facts stated in its downloaded periodic reports — the distribution plan, the implemented distribution dates, and the near-three-year cash-dividend summary rows.
-- tags: stock, 股票, dividend, 分红, 利润分配, profit distribution, dividend plan, 分红预案, ex-dividend date, 除息日, financial report, 定期报告, reference, 参考

CREATE TABLE IF NOT EXISTS stats.stock_report_dividends (
    code                       TEXT          NOT NULL,
    dividend_year              SMALLINT      NOT NULL,
    kind                       SMALLINT      NOT NULL,
    seq                        SMALLINT      NOT NULL,
    per_10_cash                NUMERIC(18,6),
    bonus_shares_per_10        NUMERIC(10,4),
    conversion_per_10          NUMERIC(10,4),
    total_cash                 NUMERIC(24,4),
    payout_ratio_pct           NUMERIC(10,4),
    record_date                DATE,
    ex_date                    DATE,
    pay_date                   DATE,
    source                     TEXT          NOT NULL DEFAULT 'SZSE_STOCK',
    report_date                DATE,
    last_updated               TIMESTAMPTZ   NOT NULL DEFAULT NOW(),

    CONSTRAINT pk_stock_report_dividends
        PRIMARY KEY (code, dividend_year, kind, seq),
    CONSTRAINT chk_stock_report_dividends_code_format
        CHECK (code ~ '^\d{6}\.(SZ|SS)$'),
    CONSTRAINT chk_stock_report_dividends_source
        CHECK (source IN ('SZSE_STOCK', 'SSE_STOCK'))
) PARTITION BY HASH (code);

-- Native hash partitions (8) keyed by code — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p07
SELECT public.create_hash_partitions('stats', 'stock_report_dividends', 8);

COMMENT ON TABLE  stats.stock_report_dividends                     IS 'Per-stock dividend facts extracted from downloaded periodic-report markdown (builds.financial_report over temps/szse_stock_reports + temps/sse_stock_reports). One row per (code, dividend_year, kind, seq); kind is the label_dim domain ''stock_report_dividend_kind'' (0=plan 预案, 1=implementation 执行情况, 2=annual summary 年度汇总). Implemented events also live in stats.stock_dividends from the structured endpoints — this table holds what the reports uniquely state (plans, payout ratios, near-three-year aggregates).';
COMMENT ON COLUMN stats.stock_report_dividends.code                IS 'Stock ticker with exchange suffix, e.g. "000002.SZ" (万科A) / "600000.SS" (浦发银行). Matches stats.stock_identity.code format.';
COMMENT ON COLUMN stats.stock_report_dividends.dividend_year       IS 'The distribution year the fact describes (分红年度) — the report''s own period year for plans, the prior year for implementations, the row year for annual summaries.';
COMMENT ON COLUMN stats.stock_report_dividends.kind                IS 'Fact kind, label_dim domain ''stock_report_dividend_kind'' (mirror _common.labels STOCK_REPORT_DIVIDEND_KIND_CODE): 0=plan (预案), 1=implementation (执行情况, carries the dates), 2=annual summary (年度汇总 from the near-three-year cash table).';
COMMENT ON COLUMN stats.stock_report_dividends.seq                 IS 'The SOURCE REPORT''s period ordinal (TAG_PERIOD_END: Q1=1, H1=2, Q3=3, FY=4) — makes re-parses idempotent and separates same-(year, kind) rows stated by different reports (an H1 interim plan seq=2 vs the FY plan seq=4). A newer report''s restatement of the same (year, kind, seq) overwrites the older row on upsert.';
COMMENT ON COLUMN stats.stock_report_dividends.per_10_cash         IS 'Cash dividend per 10 shares, pre-tax (每10股派送现金X元（含税）), in yuan. The reports state per-10-share values verbatim.';
COMMENT ON COLUMN stats.stock_report_dividends.bonus_shares_per_10 IS 'Bonus shares per 10 shares (送股X股), when the plan states one.';
COMMENT ON COLUMN stats.stock_report_dividends.conversion_per_10   IS 'Capital-reserve conversion per 10 shares (资本公积金转增X股), when the plan states one.';
COMMENT ON COLUMN stats.stock_report_dividends.total_cash          IS 'Total cash dividend payout stated in the report (合计派发现金股息总额（含税）), in yuan.';
COMMENT ON COLUMN stats.stock_report_dividends.payout_ratio_pct    IS 'Stated payout ratio — total cash dividend over net profit attributable to parent (占归属于母公司股东的净利润比例), in percent.';
COMMENT ON COLUMN stats.stock_report_dividends.record_date         IS 'Share registration date (股权登记日) — populated on kind 1 (implementation) rows.';
COMMENT ON COLUMN stats.stock_report_dividends.ex_date             IS 'Ex-dividend date (除息交易日) — populated on kind 1 (implementation) rows; A-share date.';
COMMENT ON COLUMN stats.stock_report_dividends.pay_date            IS 'Dividend payment date (派息日), when the implementation section states one.';
COMMENT ON COLUMN stats.stock_report_dividends.source              IS 'Corpus source: SZSE_STOCK (temps/szse_stock_reports) | SSE_STOCK (temps/sse_stock_reports).';
COMMENT ON COLUMN stats.stock_report_dividends.report_date         IS 'Period end of the source report the row was parsed from (provenance) — e.g. 2024-12-31 for a 2024FY report.';
COMMENT ON COLUMN stats.stock_report_dividends.last_updated        IS 'When this row was last upserted. DEFAULT NOW() — updated automatically by every bulk upsert.';

-- ----------------------------------------------------------------------------
-- Index: cross-stock lookups by ex-dividend date (screener-style queries);
-- per-code reads are served by the PK itself.
-- ----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_stock_report_dividends_exdate
    ON stats.stock_report_dividends (ex_date);
