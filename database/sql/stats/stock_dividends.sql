-- ============================================================================
--  Stock Dividends (利润分配/分红) — per-stock dividend history
--  Sources (builds/stock/dividends/__main__.py, FIRST → fallback per code):
--    REPORT — the stock financial-report corpus' implementation facts
--      (builds.financial_report parses temps/szse_stock_reports/**.md
--      into stats.stock_report_dividends kind=implementation; the build
--      maps per-10 cash → per share and folds on (code, ex_dividend_date))
--    SSE — downloads.stock.sse.dividend CSVs in temps/sse_archive/
--      (SSE commonQuery.do, sqlId COMMON_SSE_CP_GPJCTPZ_GPLB_LRFP_FH_L)
--    SZSE — downloads.stock.szse.dividend CSVs in temps/szse_archive/
--      (cninfo webapi.cninfo.com.cn p_sysapi1139 分红转增信息)
--
--  TWO row kinds (2026-12-06):
--    • IMPLEMENTED EVENTS — ex_dividend_date set; one row per
--      (code, ex_dividend_date). Ex-dividend date is the natural key —
--      it is the date the stock starts trading without the right to the
--      dividend, and SSE only ever publishes one dividend event per
--      ex-dividend date per stock.
--    • OUTSTANDING PLANS — ex_dividend_date NULL; an ANNOUNCED
--      distribution the report corpus knows but no implementation has
--      landed yet (source='REPORT', dividend_year set). The build
--      folds a year's plan facts per (code, dividend_year), skips
--      plans an implemented event already covers (same per-share,
--      ex-date after the announcement), and PURGES a plan row once
--      that event arrives — the plan is the pre-implementation face
--      of a dividend, never a second row for a landed one. Consumers
--      of dated events filter ex_dividend_date IS NOT NULL.
--
--  Notes:
--    • announcement_date is left NULL for SSE and REPORT implementation
--      rows — neither the SSE 分红 API nor the report implementation
--      sections carry 公告日期 (the column exists for forward
--      compatibility; SZSE populates it). Plan rows carry the source
--      report's report_date there.
--    • All per-share amounts are in yuan (per single share, NOT per 10 shares
--      — the SSE API already returns per-share values).
--    • total_dividend is in 元 (yuan) and total_shares in shares — scaled
--      ×10,000 from the SSE CSV's 万元 / 万股 native units at build time
--      (2026-12-09 unit consolidation: every currency amount stores yuan).
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each stock's dividend history — implemented events (per-share
--   amounts and ex-dividend dates) plus outstanding announced plans
--   (ex-dividend date NULL until implemented).
-- tags: stock, 股票, dividend, 分红, ex-dividend date, 除息日, reference, 参考


CREATE TABLE IF NOT EXISTS stats.stock_dividends (
    code                          TEXT          NOT NULL,
    name                          TEXT,
    announcement_date             DATE,
    record_date                   DATE,
    ex_dividend_date              DATE,         -- NULL = outstanding announced plan
    dividend_year                 SMALLINT,     -- the distribution's plan year (NULL for CSV rows)
    dividend_per_share_pre_tax    NUMERIC(18,6),
    dividend_per_share_post_tax   NUMERIC(18,6),
    total_dividend                NUMERIC(24,4),  -- 元 (yuan); ×1e4 of the SSE CSV's 万元
    pre_close_price               NUMERIC(18,4),
    open_price                    NUMERIC(18,4),
    total_shares                  NUMERIC(24,4),  -- shares; ×1e4 of the SSE CSV's 万股
    source                        TEXT          NOT NULL DEFAULT 'SSE',
    last_updated                  TIMESTAMPTZ   NOT NULL DEFAULT NOW(),

    CONSTRAINT uq_stock_dividends_code_exdate UNIQUE (code, ex_dividend_date),
    CONSTRAINT chk_stock_dividends_code_format
        CHECK (code ~ '^\d{6}\.(SZ|SS|BJ|HK)$'),
    CONSTRAINT chk_stock_dividends_source
        CHECK (source IN ('SSE', 'SZSE', 'BSE', 'HK', 'MANUAL', 'REPORT'))
) PARTITION BY HASH (code);

-- Native hash partitions (8) keyed by code — created via the shared util
-- (database/sql/00_partition_utils.sql); children are named _p00.._p07
SELECT public.create_hash_partitions('stats', 'stock_dividends', 8);

-- One OUTSTANDING plan per (code, plan year); implemented events keep the
-- (code, ex_dividend_date) unique above. A partial index on the partitioned
-- table — the predicate's rows still carry the partition key.
CREATE UNIQUE INDEX IF NOT EXISTS uq_stock_dividends_outstanding_plan
    ON stats.stock_dividends (code, dividend_year)
    WHERE ex_dividend_date IS NULL AND dividend_year IS NOT NULL;


COMMENT ON TABLE  stats.stock_dividends                              IS 'Per-stock dividend (利润分配/分红) history: implemented events one row per (code, ex_dividend_date) — REPORT (financial-report implementation facts from stats.stock_report_dividends — first), then the SSE/SZSE {code}_dividend.csv files in temps/{sse,szse}_archive/ (fallback) — plus outstanding announced plans (ex_dividend_date NULL, dividend_year set, source REPORT). Used by the stock OHLC chart to mark ex-dividend events and by the pe_and_dividends TTM windows.';
COMMENT ON COLUMN stats.stock_dividends.code                          IS 'Stock ticker with exchange suffix, e.g. "600008.SS" (首创环保). Matches the format used in stats.stock_identity.code.';
COMMENT ON COLUMN stats.stock_dividends.name                          IS 'Stock short name (证券简称). May be NULL when source CSV omits it.';
COMMENT ON COLUMN stats.stock_dividends.announcement_date             IS 'Announcement date (公告日期). NULL for SSE — the SSE 分红 API does not return this field. Populated when source = SZSE/BSE; plan rows carry the source report''s report_date.';
COMMENT ON COLUMN stats.stock_dividends.record_date                   IS 'Share registration date (股权登记日) — last day to buy the stock and still receive the dividend.';
COMMENT ON COLUMN stats.stock_dividends.ex_dividend_date              IS 'Ex-dividend date (除息交易日) — first day the stock trades without the right to the dividend. The implemented-event key (unique per code; SSE only ever publishes one dividend event per ex-dividend date per stock). NULL = an OUTSTANDING announced plan — the distribution is known from the report corpus but not implemented yet; the row is purged once its event lands.';
COMMENT ON COLUMN stats.stock_dividends.dividend_year                 IS 'The distribution''s plan year (分红所属年度, e.g. 2025 = the 2025 annual distribution) — what the report facts state. NULL for the CSV event rows: the SSE/SZSE APIs date events, they do not name the plan year.';
COMMENT ON COLUMN stats.stock_dividends.dividend_per_share_pre_tax    IS 'Dividend per share, pre-tax (每股红利含税), in yuan per single share. SSE API returns per-share values (not per-10-share).';
COMMENT ON COLUMN stats.stock_dividends.dividend_per_share_post_tax   IS 'Dividend per share, post-tax (每股红利税后), in yuan per single share.';
COMMENT ON COLUMN stats.stock_dividends.total_dividend                IS 'Total dividend payout (分红总额), in yuan (元) — scaled ×10,000 from the SSE CSV''s 万元 native unit at build time (2026-12-09 unit consolidation).';
COMMENT ON COLUMN stats.stock_dividends.pre_close_price               IS 'Closing price on the day BEFORE ex-dividend (除息前日收盘价), in yuan.';
COMMENT ON COLUMN stats.stock_dividends.open_price                    IS 'Ex-dividend opening quote (除息报价), in yuan. Theorised open = pre_close - dividend_per_share_pre_tax.';
COMMENT ON COLUMN stats.stock_dividends.total_shares                 IS 'Total shares outstanding on the record date (股权登记日总股本), in shares — scaled ×10,000 from the SSE CSV''s 万股 native unit at build time (2026-12-09 unit consolidation).';
COMMENT ON COLUMN stats.stock_dividends.source                        IS 'Data source: REPORT (financial-report implementation facts, first) / SSE (default) / SZSE / BSE / HK / MANUAL. An outstanding plan row is always REPORT.';
COMMENT ON COLUMN stats.stock_dividends.last_updated                  IS 'When this row was last upserted. DEFAULT NOW() — updated automatically by every bulk upsert.';

-- ----------------------------------------------------------------------------
-- Indexes
--   (a) code-ascending lookups (dominant access pattern — UI stock OHLC chart
--       queries all dividends for a single code to overlay as event markers)
--       are served by the (code, ex_dividend_date) unique constraint itself
--       — the legacy secondary index is dropped.
--   (b) ex_dividend_date-ascending: cross-stock queries by date (e.g. "all
--       dividends announced today") — useful for screener-style pages.
--   (c) outstanding plans: uq_stock_dividends_outstanding_plan above —
--       one per (code, dividend_year).
-- ----------------------------------------------------------------------------
CREATE INDEX IF NOT EXISTS idx_stock_dividends_exdate
    ON stats.stock_dividends (ex_dividend_date);
