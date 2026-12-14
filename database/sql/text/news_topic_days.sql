-- ============================================================================
--  Table: text.news_topic_days — the MARKET side of the keyword presence:
--  the corpus's own attention volume per trading day.
--
--  ONE row per trading day: how many articles the basis (digested,
--  non-fake, non-blocked origin) carries that day — the denominator of
--  text.news_topic_presence.share — how many distinct keywords fired,
--  how many topics were talked about at all, and the attention
--  increment z of the article count against its trailing baseline.
--
--  WHAT IT MEANS (verified on the built table 2026-12-13, 2020+): the
--  day's total article count is a SAME-DAY volatility proxy — its
--  trailing z co-moves with the SSE Composite's ABSOLUTE return (r 0.33;
--  the signed return ~0), with little next day (0.08). Days below z 1
--  average a 0.63% absolute move and a >= 2% move 1.5% of the time;
--  days at z >= 3 average 2.58% and 74%. News volume spikes on big
--  market days; it does not call them.
--
--  This table is also the panel's coverage ledger: the panel holds
--  EVERY trading day from its first article day — a day the corpus has
--  no digested, non-blocked article for carries a zero-article row (an
--  UNCOVERED day: no z, and the topic rows no reading). The incremental
--  run writes the trading days it lacks, the uncovered days whose
--  articles have arrived since (a repaired upstream gap), and a grace
--  tail.
--  Writer: text.news_topics (incremental; --force truncates and
--  rebuilds). ALL INSERTs are in Python — no INSERT SQL in this file.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: The news corpus's daily attention volume — articles, distinct keywords and topics per trading day, with the article count's increment against its trailing baseline (a same-day market volatility proxy).
-- tags: news volume, 新闻数量, news attention, 新闻关注度, market attention, 市场关注度, corpus coverage, 语料覆盖, article count, 文章数, text metrics, 文本指标, reference, 参考


CREATE TABLE IF NOT EXISTS text.news_topic_days (
    date          DATE                   NOT NULL,  -- trading day the row speaks for (weekend/holiday articles roll forward to the next trading day)
    n_articles    INTEGER                NOT NULL,  -- distinct articles of the basis (digested, non-fake, non-blocked origin) that trading day
    n_keywords    INTEGER                NOT NULL,  -- distinct keywords that fired that day
    n_topics      INTEGER                NOT NULL,  -- distinct topics with at least one article that day
    base_articles DOUBLE PRECISION,                 -- mean n_articles over the trailing 60 trading days, the day itself excluded (min 20 covered days)
    z             DOUBLE PRECISION,                 -- the ATTENTION increment: (sqrt(n_articles) - trailing mean)/sd on the sqrt-count scale, sd floored at 0.35
    CONSTRAINT pk_news_topic_days PRIMARY KEY (date)
);

COMMENT ON TABLE text.news_topic_days IS
  'The news corpus''s daily attention volume — one row per trading day: '
  'the articles of the basis (digested, non-fake, non-blocked origin), '
  'the distinct keywords and topics that fired, and the article count''s '
  'trailing-60d z. A SAME-DAY volatility proxy (r 0.33 with the '
  'index''s absolute move, ~0 with its sign) — never a forecast. Also '
  'the keyword-presence panel''s coverage ledger. Source of record: the '
  'text.news_topics pipeline.';

COMMENT ON COLUMN text.news_topic_days.date IS
  'The trading day the row speaks for (a weekend/holiday article rolls '
  'FORWARD to the next SSE Composite trading day).';

COMMENT ON COLUMN text.news_topic_days.n_articles IS
  'Distinct articles of the basis that trading day — the denominator of '
  'text.news_topic_presence.share. 0 = an UNCOVERED day (no digested, '
  'non-blocked article reached the basis): no reading, never "no news"';

COMMENT ON COLUMN text.news_topic_days.n_keywords IS
  'Distinct keywords that fired that day.';

COMMENT ON COLUMN text.news_topic_days.n_topics IS
  'Distinct topics (industries + market-state families + themes) with '
  'at least one article that day.';

COMMENT ON COLUMN text.news_topic_days.base_articles IS
  'The expected article count: mean n_articles over the trailing 60 '
  'trading days with the day itself excluded (min 20 covered days).';

COMMENT ON COLUMN text.news_topic_days.z IS
  'THE ATTENTION increment: (sqrt(n_articles) - trailing-60-trading-day '
  'mean) / sd on the sqrt-count scale, the day excluded (min 20 covered '
  'days), sd floored at 0.35. A same-day reader of the market''s '
  'activity (r 0.33 with the index''s absolute move; a z >= 3 day '
  'averages a 2.58% absolute move), with little next day (0.08).';
