-- ============================================================================
--  Table: text.news_topic_keywords — the keyword grain under
--  text.news_topic_presence: WHICH words carried each topic each trading
--  day. This is the explicit keyword -> topic mapping in action — the
--  vocabulary (static.keyword_maps) says which keywords belong to a
--  topic, this table says how often each of them fired.
--
--  ONE row per (trading day, topic, keyword), only for keywords that
--  fired (n_articles >= 1). Topic identity mirrors the presence table
--  (static.label_dim 'news_topic_kind': 0 industry = industry_id,
--  1 market_state = 'kw_market' code, 2 theme = 'kw_theme' code). A
--  keyword mapped to several categories has one row per topic it
--  serves.
--
--  n_articles counts DISTINCT articles carrying the keyword; the topic's
--  presence (text.news_topic_presence.n_articles) counts articles
--  carrying ANY of its keywords, so a topic's keyword rows do NOT sum to
--  its presence (one article often carries several words of a topic).
--  z is the keyword's own presence increment — the word that broke out
--  inside a trending topic.
--
--  Article basis and the trading-day roll: as text.news_topic_presence.
--  Writer: text.news_topics (incremental by missing trading day with a
--  grace tail; --force truncates and rebuilds). ALL INSERTs are in
--  Python — no INSERT SQL in this file.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Which keywords carried each news topic each trading day — the per-keyword article counts and each word's own increment, the explicit keyword-to-topic mapping in action.
-- tags: keyword mapping, 关键词映射, keyword count, 关键词计数, topic keywords, 话题关键词, trending words, 热词, news vocabulary, 新闻词表, text metrics, 文本指标, reference, 参考


CREATE TABLE IF NOT EXISTS text.news_topic_keywords (
    date          DATE                   NOT NULL,  -- trading day the row speaks for (weekend/holiday articles roll forward to the next trading day)
    topic_kind    SMALLINT               NOT NULL,  -- label code (static.label_dim 'news_topic_kind'): 0=industry 1=market_state 2=theme
    industry_id   TEXT,                             -- topic_kind 0 only: the keyword-mapped industry_id; NULL otherwise
    category_code SMALLINT,                        -- topic_kind 1: 'kw_market' code; topic_kind 2: 'kw_theme' code; NULL for industry topics
    keyword       TEXT                   NOT NULL,  -- the keyword (static.keyword_maps.keyword) that fired for the topic
    n_articles    INTEGER                NOT NULL,  -- distinct articles (digested, non-fake, non-blocked origin) carrying the keyword that day
    n_mentions    INTEGER                NOT NULL,  -- total occurrences of the keyword across those articles
    base_articles DOUBLE PRECISION,                 -- mean n_articles over the trailing 60 trading days, the day itself excluded (min 20 covered days)
    z             DOUBLE PRECISION,                 -- the keyword's presence increment: (sqrt(n) - trailing mean)/sd on the sqrt-count scale, sd floored at 0.35
    -- Row identity (below) is the COALESCE unique index, NOT a PRIMARY
    -- KEY: a topic's identity is its industry_id OR its category code,
    -- and a PK column may not be NULL.
    CONSTRAINT ck_news_topic_keywords_target CHECK (
        (topic_kind = 0 AND industry_id IS NOT NULL AND category_code IS NULL) OR
        (topic_kind IN (1, 2) AND industry_id IS NULL AND category_code IS NOT NULL))
);

-- One row per (trading day, topic, keyword) — the topic's identity is
-- its industry_id (kind 0) or its category_code (kinds 1-2).
CREATE UNIQUE INDEX IF NOT EXISTS uq_news_topic_keywords_keyword
    ON text.news_topic_keywords (date, topic_kind,
                                 COALESCE(industry_id, category_code::TEXT),
                                 keyword);

-- The incremental per-day purge.
CREATE INDEX IF NOT EXISTS ix_news_topic_keywords_date
    ON text.news_topic_keywords (date);

COMMENT ON TABLE text.news_topic_keywords IS
  'The keyword grain under text.news_topic_presence — one row per '
  '(trading day, topic, keyword) for the keywords that fired: how many '
  'digested, non-fake, non-blocked articles carried the word and the '
  'word''s own increment against its trailing baseline. The explicit '
  'keyword -> topic mapping in action (static.keyword_maps names the '
  'words, this table counts them). Source of record: the '
  'text.news_topics pipeline — rows land only via its inserts after the '
  'per-day purge.';

COMMENT ON COLUMN text.news_topic_keywords.date IS
  'The trading day the row speaks for (a weekend/holiday article rolls '
  'FORWARD to the next SSE Composite trading day).';

COMMENT ON COLUMN text.news_topic_keywords.topic_kind IS
  'The topic family, as its static.label_dim (''news_topic_kind'') '
  'SMALLINT code: 0 = industry, 1 = market_state (kw_market), '
  '2 = theme (kw_theme).';

COMMENT ON COLUMN text.news_topic_keywords.industry_id IS
  'topic_kind 0 only: the industry the keyword maps to '
  '(static.keyword_maps.industry_id). NULL otherwise.';

COMMENT ON COLUMN text.news_topic_keywords.category_code IS
  'Sub-type selected by topic_kind (static.label_dim): the '
  '''kw_market'' code when topic_kind = 1, the ''kw_theme'' code when '
  'topic_kind = 2. NULL for industry topics.';

COMMENT ON COLUMN text.news_topic_keywords.keyword IS
  'The keyword that fired (a static.keyword_maps extraction row of one '
  'of the three audit families). A keyword mapped to several categories '
  'carries one row per topic it serves.';

COMMENT ON COLUMN text.news_topic_keywords.n_articles IS
  'Distinct articles carrying the keyword that trading day. A topic''s '
  'keyword rows do NOT sum to the topic''s presence — one article often '
  'carries several words of the same topic.';

COMMENT ON COLUMN text.news_topic_keywords.n_mentions IS
  'Total occurrences (SUM of text.news_keywords.count) of the keyword '
  'across those articles.';

COMMENT ON COLUMN text.news_topic_keywords.base_articles IS
  'The keyword''s expected count under this topic: mean n_articles over '
  'the trailing 60 trading days with the day itself excluded (min 20 '
  'covered days). NULL before the window fills.';

COMMENT ON COLUMN text.news_topic_keywords.z IS
  'The keyword''s own presence increment: (sqrt(n_articles) - trailing '
  'mean) / sd on the sqrt-count scale, the day excluded, sd floored at '
  '0.35. Read it inside a trending topic to see WHICH word broke out; '
  'a keyword-day is a small count, so one article on a rare word reads '
  'as a large z — read it next to n_articles and base_articles.';
