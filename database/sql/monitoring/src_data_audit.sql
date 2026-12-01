-- ============================================================================
--  Source-data audit — per-member coverage of the raw source datasets,
--  one row per (src_type, code): how many days of source data the member
--  has (n_days) and the first / last date seen.
--
--  THE TYPE AXIS — src_type (label domain 'src_type'): WHICH source
--  dataset a row covers. The three SECURITY datasets keep the numbers and
--  labels the audit carried while its type column was sec_type (0 etf |
--  1 index | 2 stock): the column moved off the security-only sec_type
--  domain on 2026-11-28, when the two TEXT datasets joined (3 news |
--  4 ai_daily) — a news pipeline and the AI daily flow are source
--  datasets, not security classes, so they never enter sec_type. code is
--  the dataset's own member key: a security code for etf / index /
--  stock, text.news.source for news, the store member for ai_daily.
--
--  Rows per src_type, and the build that refreshes them:
--    index → builds.classification (coverage fetched fresh from
--            stats.index_identity; synthetic DUMMY_* indices are skipped
--            — no source data of their own)
--    stock → builds.classification (per-code coverage from
--            stats.stock_identity)
--    etf   → builds.etf (the OHLCV-universe days)
--    news  → builds.text (builds.text.src_data_audit): one row per news
--            PIPELINE source of the loaders registry
--            (builds.text.loaders.ALL_SOURCES minus ai_daily — gov /
--            gov_policy / gov_yaowen / ndrc / pboc_lpr / pboc_omo /
--            pboc_oma / zhihu); code = text.news.source.
--    ai_daily → builds.text (the same step): the AI daily flow's three
--            stores — code 'ai_daily' = the answers in text.news (source
--            'ai_daily'), 'qa' = the Q&A in llm.llm_qa (category
--            market_daily, by Shanghai qa day), 'refs' = the web-search
--            reference hits (every text.news source OUTSIDE the pipeline
--            registry). The news rows + the ai_daily rows partition
--            text.news exactly.
--
--  n_days is DAYS OF DATA on every row: COUNT(*) of the security's
--  identity rows for etf / index / stock (one row per day), COUNT of
--  DISTINCT article dates for the text rows (many articles per day).
--
--  MIGRATED out of the security classification cache (the former
--  database/sec_statics/sec_classification.json, now the sec_classification/
--  shard tree) on 2026-10-10: its per-index n_days / first_date / last_date
--  entries were build-time DATA parked in a hand-editable STATIC cache.
--  stats.sec_classification keeps its DENORMALIZED copies of the three
--  columns for the security rows (live-data + stock + nav services read
--  them there); this table is the audit view of the same numbers for the
--  monitoring UI — filter by src_type, search by code / name, spot
--  members with thin or stale coverage.
--
--  PK (src_type, code) doubles as the search/filter index for the UI's
--  Source Data Audit table (GET /api/monitor/src-data-audit); the
--  standalone src_type index gives the per-type totals and type-filtered
--  scans an index-only path.
--
--  Current-state upsert, not append-only: one row per member, refreshed
--  by its build. Row count is bounded by the universe (~20k), so no
--  retention purge. Code conventions match sec_classification: index / etf
--  codes are bare 6-digit, stock codes carry the .SZ/.SS exchange suffix.
--
--  Applied after 06_db_health.sql.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The source-data coverage audit — days of raw data plus first / last date per audited member: each index, ETF and stock, each news pipeline source, and the AI daily summary stores.
-- tags: source data audit, 源数据审计, data coverage, 数据覆盖, coverage days, freshness, 时效, first date, last date, news sources, 新闻来源, ai daily, AI日报, index, 指数, etf, stock, 股票, monitoring, 监控, reference, 参考

CREATE TABLE IF NOT EXISTS monitor.src_data_audit (
    src_type    SMALLINT    NOT NULL CHECK (src_type IN (0, 1, 2, 3, 4)),  -- label code (static.label_dim 'src_type'): 0=etf 1=index 2=stock 3=news 4=ai_daily
    code        TEXT        NOT NULL,
    name        TEXT,                          -- display name; text-source rows only (NULL for securities — JOINed from sec_classification at read time)
    exchange    TEXT,
    board       SMALLINT,   -- label code (static.label_dim 'board'): 0=MAIN 1=STAR 2=GEM 3=BSE; stock rows only, NULL otherwise
    n_days      INTEGER     NOT NULL DEFAULT 0,
    first_date  DATE,
    last_date   DATE,
    updated_at  timestamptz NOT NULL DEFAULT now(),

    CONSTRAINT pk_src_data_audit PRIMARY KEY (src_type, code)
);

COMMENT ON TABLE  monitor.src_data_audit             IS 'Source-data coverage audit: n_days / first_date / last_date per (src_type, code) over every raw source dataset — the etf / index / stock identity tables (security rows) and the news + AI daily text datasets. Written by builds.classification (index from stats.index_identity, stock from stats.stock_identity), builds.etf (etf rows from its OHLCV universe) and builds.text (news pipeline sources + the AI daily stores, aggregated over text.news / llm.llm_qa); read by the monitoring UI via GET /api/monitor/src-data-audit.';
COMMENT ON COLUMN monitor.src_data_audit.src_type    IS 'WHICH source dataset the row covers — SMALLINT label code, static.label_dim ''src_type'': 0 = etf, 1 = index, 2 = stock (the three security datasets), 3 = news (one row per news pipeline source), 4 = ai_daily (the AI daily flow''s stores). PK component — the UI''s type filter hits this. The audit''s type column was the sec_type domain until 2026-11-28; the security codes 0..2 kept their numbers and labels through the widening, and the text datasets never join sec_type (they are not security classes).';
COMMENT ON COLUMN monitor.src_data_audit.code        IS 'The dataset''s own member key. etf / index / stock: the security code, same convention as stats.sec_classification (index/etf bare 6-digit 000300 / 510050, stock WITH exchange suffix 000001.SZ; synthetic DUMMY_* indices are never written). news: text.news.source of a news PIPELINE source (gov / gov_policy / gov_yaowen / ndrc / pboc_lpr / pboc_omo / pboc_oma / zhihu). ai_daily: the store member — ''ai_daily'' the answers in text.news, ''qa'' the Q&A in llm.llm_qa, ''refs'' the web-search reference hits. PK component — the UI''s code search hits this.';
COMMENT ON COLUMN monitor.src_data_audit.name        IS 'Display name of the audited member — written by the news / ai_daily rows only (the pipeline-source and AI daily store names, builds.text.src_data_audit). NULL for etf / index / stock rows, whose names are JOINed in from stats.sec_classification at read time.';
COMMENT ON COLUMN monitor.src_data_audit.exchange    IS 'Listing venue when one applies — TEXT (the deliberate label-code exception, same values as stats.sec_classification.exchange: SS / SZ / GEM / STAR / BJ / HK / OVERSEAS). index → derived from code prefix + name/sector (never stored on index_identity); stock → stats.stock_identity.exchange (code suffix); etf → stats.sec_classification.exchange. NULL = no venue applies (OTC feeder funds, and every news / ai_daily row).';
COMMENT ON COLUMN monitor.src_data_audit.board       IS 'Listing board — SMALLINT label code, domain ''board'' (static.label_dim): 0 = MAIN, 1 = STAR, 2 = GEM, 3 = BSE. Stock rows only, carried from stats.stock_identity.board; NULL for index/etf rows (the board concept does not apply) and every news / ai_daily row.';
COMMENT ON COLUMN monitor.src_data_audit.n_days      IS 'Days of source data. etf / index / stock: COUNT(*) of the security''s identity-table rows (one row per day; etf = the OHLCV-universe days, same value as stats.sec_classification.n_days). news + ai_daily ''refs'': COUNT of DISTINCT text.news.date over the member''s articles. ai_daily ''ai_daily'': DISTINCT answer dates; ''qa'': DISTINCT Shanghai qa days in llm.llm_qa (category market_daily). 0 = the member has no source data at all.';
COMMENT ON COLUMN monitor.src_data_audit.first_date  IS 'Earliest source-data date (MIN of the identity / article / qa dates). NULL = no source data.';
COMMENT ON COLUMN monitor.src_data_audit.last_date   IS 'Latest source-data date (MAX of the identity / article / qa dates) — a last_date far behind today flags stale / dead data for the member. NULL = no source data.';
COMMENT ON COLUMN monitor.src_data_audit.updated_at  IS 'When the member''s build last refreshed this row (upsert timestamp — classification / ETF / text build cadence).';

-- Index-only path for the per-type totals (GROUP BY src_type) and
-- type-filtered scans that don't need the code payload.
CREATE INDEX IF NOT EXISTS idx_src_data_audit_src_type
    ON monitor.src_data_audit (src_type);
