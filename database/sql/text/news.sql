-- ============================================================================
--  News + extracted keywords
--  Tables: text.news, text.news_groups, text.news_group_items,
--          text.news_keywords, text.news_embeddings
--    text.news             — one raw article per (title, source, date), with
--                            a surrogate news_id (identity) other tables map
--                            to. The PK is (title_hash, source, date) over
--                            the generated md5(title) — same natural-key
--                            semantics, but indexable: a btree PK on the
--                            raw TEXT title died on >2704-byte values
--                            (ProgramLimitExceededError, 2026-11-20
--                            builds.text crash on a 4872-byte title).
--                            Search is implemented in Python, not SQL:
--                            the keyword rows and the weighted search_tsv
--                            tsvector are both written by the pipeline.
--    text.news_groups      — reference-set entity: a group of news articles
--                            cited together (e.g. the sources behind one AI
--                            QA answer). Membership lives in the junction.
--    text.news_group_items — junction: which articles belong to which group.
--    text.news_keywords    — per-article keyword frequency, keyed by
--                            (keyword, news_id). The keyword-level corpus
--                            stats (doc_freq, idf) are NOT on the rows —
--                            they are the view text.news_keyword_stats
--                            (news_keyword_stats.sql), computed on read.
--                            Until 2026-11-27 they were duplicated on every
--                            row and rewritten by the pipeline.
--    text.news_embeddings  — per-article content embedding (NOT IN USE yet).
--
--  Embedding dims = 1536 (OpenAI text-embedding-3-small) for now; revisit
--  (1024 = BAAI/bge-m3) when the embedding pipeline is built.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The news corpus — one raw article per source per day, with industry tags and a full-text search vector.
-- tags: news, 新闻, corpus, 语料, articles, 文章, sentiment, 情绪, full-text search, 全文检索
--
--  PARTITIONING — design of record, DEFERRED behind a measured trigger
--  (2026-11-27 study). Do NOT hash-partition this family the way the
--  stats/analysis tables are: Postgres requires every unique constraint to
--  include the partition key, and text.news carries the natural-key PK
--  (title_hash, source, date), UNIQUE (news_id) and six inbound FKs —
--  HASH (news_id) makes the natural-key upsert (ON CONFLICT (title_hash,
--  source, date)) impossible, HASH (title_hash) drops every news_id FK, and
--  neither prunes a date window. The read/write trouble once attributed to
--  the missing partitions was builds.text's per-run write pattern (whole-
--  table rewrites, unindexed title lookups) — fixed there; at 30k rows /
--  365 MB partitioning buys nothing.
--  WHEN a table crosses the trigger (database/db_table_audit.py
--  PARTITION_TRIGGER_ROWS / PARTITION_TRIGGER_BYTES — a monitor.caution_log
--  row), apply:
--    text.news             PARTITION BY RANGE (date), yearly; PK unchanged;
--                          add UNIQUE (date, news_id) for composite child FKs
--    text.news_keywords    RANGE (date); PK (date, keyword, news_id)
--    text.news_digestions  RANGE (date); PK (date, news_id), upsert key
--                          (date, news_id)
--    text.news_comments    HASH (news_id); PK (news_id, source, comment_id)
--    FKs                   keywords / digestions -> composite (date, news_id);
--                          comments / group_items / llm.llm_qa_refs dropped
--    registry + audit tables         stay unpartitioned
--  Migration per table: _new parent + partitions through +2 years, chunked
--  copy by date (one commit per partition), index + ANALYZE, name swap
--  under SET lock_timeout = '5s' with builds.text paused, then
--  python -m database.monitoring --wait-catchup / --schema-drift.


CREATE TABLE IF NOT EXISTS text.news (
    news_id       BIGINT    GENERATED ALWAYS AS IDENTITY,
    title         TEXT      NOT NULL,
    title_hash    TEXT      NOT NULL,         -- md5(title), computed by the WRITER (bulk_upsert dedupes on row-dict keys — a GENERATED column can't ride in writer rows)
    content       TEXT,
    date          DATE      NOT NULL,
    source        TEXT,                       -- gov, zhihu, ndrc, ...
    url           TEXT,
    author        TEXT,                       -- zhihu answer author; gov 来源; NULL when unknown
    industry_id   TEXT,
    sector_id     TEXT,                       -- denormalized parent sector of industry_id
    word_count    INTEGER,
    votes         INTEGER,                    -- upvotes when the source provides them (zhihu VoteUpCount); NULL otherwise
    is_big_fluctuation BOOLEAN NOT NULL DEFAULT false,  -- mapped industry's day qualified as a big move (builds.text.big_market_mv)
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    search_tsv    TSVECTOR,                   -- weighted full-text search vector: title A, content C

    -- title_hash (md5(title)), NOT the raw title: btree index entries cap
    -- at ~2704 bytes and raw titles up to ~5 KB reached the DB
    -- (ProgramLimitExceededError on pk_news, 2026-11-20). md5 preserves
    -- the (title, source, date) natural-key equivalence exactly. Writers
    -- compute it (hashlib.md5) — never insert a raw title without it.
    CONSTRAINT pk_news PRIMARY KEY (title_hash, source, date),
    CONSTRAINT uq_news_news_id UNIQUE (news_id)
);

-- Uniqueness as a standalone index (not just the table constraint) so it is
-- also created on deployments where the table already existed without
-- news_id. The keyword index's news_ids mapping relies on this.
CREATE UNIQUE INDEX IF NOT EXISTS uq_news_news_id ON text.news (news_id);

-- Filter indexes backing the UI nav (source / author / industry / sector +
-- date windows). All are filter columns of text.news list/calendar queries;
-- date DESC keeps ORDER BY date DESC walks index-ordered.
CREATE INDEX IF NOT EXISTS ix_news_source_date ON text.news (source, date DESC);
CREATE INDEX IF NOT EXISTS ix_news_industry_date ON text.news (industry_id, date DESC);
CREATE INDEX IF NOT EXISTS ix_news_sector_date ON text.news (sector_id, date DESC);
CREATE INDEX IF NOT EXISTS ix_news_author_date ON text.news (author, date DESC);
CREATE INDEX IF NOT EXISTS ix_news_date ON text.news (date DESC);

-- The big-move flag CLEAR reads only flagged rows (builds.text.big_market_mv,
-- flag_clear.sql): the flag set is ~10^2 rows of the ~2.2e4 industry-tagged
-- articles, and the former single membership UPDATE restamped all of them on
-- every run.
CREATE INDEX IF NOT EXISTS ix_news_big_fluctuation
    ON text.news (industry_id, date) WHERE is_big_fluctuation;

-- Weighted full-text search: 'simple' config over StructBERT-segmented
-- text, written by the pipeline at store time (set_search_tsv_async).
-- Query SEGMENTED the same way: search_tsv @@
-- websearch_to_tsquery('simple', tokenize_for_search(<query>)).
CREATE INDEX IF NOT EXISTS ix_news_search_tsv_gin
    ON text.news USING gin (search_tsv);

COMMENT ON COLUMN text.news.news_id IS
  'Surrogate id (identity). text.news_keywords maps (keyword, news_id), so '
  'keyword search resolves articles by id without the (title, source, date) '
  'natural-key triple.';

COMMENT ON COLUMN text.news.title_hash IS
  'md5(title), computed by the WRITER at upsert time — the PK''s title '
  'member (pk_news = title_hash, source, date). Hashed because a btree PK '
  'over the raw TEXT title breaks at the ~2704-byte index-entry cap while '
  'stored titles run to ~5 KB; md5 keeps the natural-key equivalence (same '
  'title + source + date ⇒ same row). Plain column, not GENERATED: the '
  'bulk_upsert helper dedupes key columns from the writer''s row dicts, '
  'which cannot carry a generated column. Writers upsert ON CONFLICT '
  '(title_hash, source, date); title/source/date remain plain identifying '
  'columns for reads.';

COMMENT ON COLUMN text.news.author IS
  'Author/origin when the downloader captured one: zhihu answer AuthorName, '
  'gov.cn 来源 (parsed from date_raw). NULL for ndrc/pboc (source is the org).';

COMMENT ON COLUMN text.news.sector_id IS
  'Parent sector of industry_id in the canonical taxonomy (FIN for BANKS, '
  'BROAD for BROAD_SSE, …), denormalized by the Python tagging pipeline so '
  'an L1-only scope filters on this column directly. Set iff industry_id '
  'is set; backfilled on the next builds.text run.';

COMMENT ON COLUMN text.news.is_big_fluctuation IS
  'True when the row''s mapped industry_id had a BIG market move on the '
  'row''s date: |single-day change| >= 3% AND Wilder RSI(3) of the '
  'industry composite (stats.industry_basic_stats mean_close, pool_size '
  '''all'') pinned at a rail (>= 97 up / <= 3 down). First qualifying day '
  'per industry survives; further qualifying days within 5 trading days '
  'of a surviving one stay false (cooldown). Maintained by the '
  'builds.text.big_market_mv full-recompute pass (re-runs are idempotent '
  'and re-derive the whole flag; only the rows whose flag flips are '
  'written). Renamed from is_big_market_mv.';

COMMENT ON COLUMN text.news.search_tsv IS
  'Weighted search tsvector (simple config over StructBERT-segmented text): '
  'title A, content C, POSITIONS STRIPPED (strip() — GIN indexes lexemes '
  'only and ts_rank detoasting dominated the position payload; ranking '
  'keeps the A-D weights and matched-term count, loses within-document '
  'term frequency). Written by the pipeline (set_search_tsv_async) at '
  'store time; NULL rows are unindexed rows awaiting backfill. Weight map '
  '+ write contract: TSV_SPECS (_common/tokenization/search_indexing.py).';

COMMENT ON TABLE text.news IS
  'Raw news articles. One row per (title, source, date). content holds the '
  'article body; industry_id / sector_id link to the industry taxonomy when '
  'applicable.';
