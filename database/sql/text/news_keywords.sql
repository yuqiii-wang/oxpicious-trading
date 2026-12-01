

-- ============================================================================
--  Per-article keyword frequencies. PK is (keyword, news_id): one row per
--  article per keyword. The keyword-level corpus stats (doc_freq / idf)
--  are NOT stored here: they live at keyword grain in the view
--  text.news_keyword_stats (database/sql/text/news_keyword_stats.sql),
--  computed from these rows on read.
--
--  Until 2026-11-27 both stats were duplicated on EVERY row of their
--  keyword and rewritten by builds.text. A keyword-level value at row grain
--  means one new article rewrites every row of each keyword it mentions
--  (271k of 436k rows for 19 new articles; the whole table on a big day),
--  and no reader used the per-row columns. No SQL functions/triggers: the
--  pipeline owns the writes.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Per-article keyword frequencies — the search and audit vocabulary in action.
-- tags: keywords, 关键词, search, 检索, audit, 审计


CREATE TABLE IF NOT EXISTS text.news_keywords (
    news_id               BIGINT      NOT NULL,
    keyword               TEXT        NOT NULL,
    date                  DATE        NOT NULL,  -- denormalized for join convenience
    industry_id           TEXT,                  -- denormalized from text.news
    today_industry_change DOUBLE PRECISION,      -- industry's change on this date or next date if today is holiday
    count                 INTEGER,               -- raw count in the article
    count_pct             NUMERIC(6,4),          -- count / article_word_count
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT pk_news_keywords PRIMARY KEY (keyword, news_id),
    CONSTRAINT fk_news_keywords_news FOREIGN KEY (news_id)
        REFERENCES text.news (news_id)
);


CREATE INDEX IF NOT EXISTS ix_news_keywords_news_id
    ON text.news_keywords (news_id);

-- today_industry_change refresh joins (industry_id, date) per touched article.
CREATE INDEX IF NOT EXISTS ix_news_keywords_industry_date
    ON text.news_keywords (industry_id, date);

-- The keyword rows' own (denormalized) article date. Windowed reads of the
-- keyword table (text.news_audit's audit_keywords, news_text_daily's
-- mention_articles) filter on it so they start from the dated rows instead
-- of every keyword row in the corpus.
CREATE INDEX IF NOT EXISTS ix_news_keywords_date
    ON text.news_keywords (date);
