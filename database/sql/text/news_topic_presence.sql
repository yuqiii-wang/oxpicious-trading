-- ============================================================================
--  Table: text.news_topic_presence — the daily keyword-presence panel per
--  TOPIC: what the news corpus talked about each trading day, and by how
--  much more than usual.
--
--  ONE row per (trading day, topic). A TOPIC is one category of the
--  seeded keyword vocabulary (static.keyword_maps — THE explicit
--  keyword -> category map; the topic's keywords are the rows that name
--  it), in three kinds (static.label_dim 'news_topic_kind'):
--    0 industry     industry_id    = the keyword-mapped industry (a
--                                 canonical stats.sec_classification
--                                 industry_id)
--    1 market_state category_code  = 'kw_market' code — a market-state
--                                 word family (px_up, sharp_dn, vol_up …)
--    2 theme        category_code  = 'kw_theme' code — a macro-policy
--                                 theme (monetary, fiscal, trade …)
--  An article counts for EVERY topic one of its extracted keywords maps
--  to — NOT for the article's single industry tag: 91% of the
--  industry-keyword mentions sit in articles tagged with another
--  industry (2026-12-13 inventory — a broad-market recap that talks
--  about banks is tagged BROAD_SSE), so the keyword's own mapping is
--  the only honest per-industry count.
--
--  Article basis: digested, non-fake (text.news_digestions.is_fake_news
--  false) articles from non-blocked origins (text.news_providers.
--  is_blocked false), like text.news_keyword_audit; the article's
--  calendar date rolls FORWARD to the SSE Composite trading calendar.
--
--  WHAT THE INCREMENT MEANS — verified on the built table 2026-12-13
--  (2020-01-06..2026-12-11, INDUSTRY topics vs their
--  stats.industry_basic_stats 'all' composite; 158,334 topic-days):
--    * z is a SAME-DAY, MAGNITUDE-ONLY reader of the topic's underlying.
--      Over all topic-days the industry's average absolute move is 1.22%
--      and a >= 2% move happens 14.2% of the time; on an elevated day
--      (trend_level >= 1) 1.85% / 28.0%, on a BURST day (>= 2) 2.25% /
--      34.2%, on a strong burst (3) 3.07% / 43.6% — the correlation is
--      with the move's SIZE (r 0.125 with |ret|), barely its sign (+0.04
--      with ret).
--    * the link is MONOTONE in the increment: the mean same-day move
--      rises 1.16% (z < 1) -> 1.36% (z 1..1.5) -> 1.49% (1.5..2) ->
--      1.66% (2..3) -> 2.43% (z >= 3).
--    * it carries NO forward relation: a talk-only burst (no >= 2% move
--      that day) is followed by a >= 2% move 14.0% of the time — the
--      14.1% base rate. State, never a forecast. (A >= 3% move WITHOUT a
--      burst is followed by one 33.8% of the time — volatility
--      clustering, which belongs to the price, not the talk.)
--    * the causality runs both ways on the same day: on the industry's
--      >= 3% move days the topic's share_z averages +0.28 against -0.01
--      on < 1% days (up-moves +0.37, down-moves +0.17) — the news
--      reacts to the move as much as it accompanies it.
--    * it differs by industry — of 97 industries with a composite, 15
--      correlate above 0.20 with the move's size (brokers +0.33: burst
--      day 3.1% vs 1.1%; semis +0.29: 4.4% vs 1.7%; banks, baijiu, coal,
--      real estate similar) and 59 above 0.10; 3 not at all.
--    * on burst days the sharp up-talk / down-talk INSIDE the topic's
--      articles reads the move's direction (r 0.32 with the signed
--      return, 0.14 on other days): a burst leaning up / down by >= 2
--      articles averages +1.66% / -2.02% (n 1,519 / 690), by >= 4
--      +2.32% / -2.21% with the sign right 72% / 75% of the time.
--    * several topics trend a day: on average 2.4 bursts a day (p90 6,
--      max 74), 5.9 a day since 2026-11; half the days have none, a day
--      that has one averages 4.8. 88% of bursts last one day, yet a
--      burst day makes another one tomorrow 7.7x more likely than base.
--  The MARKET-STATE and THEME topics read the SSE Composite the same
--  way (mean |move| 0.66% below z 1 -> 2.35% at z >= 3, a >= 2% move
--  3.1% -> 63.4% of the time), and a burst of a signed family is the
--  day's direction itself: break_dn -1.47%, sharp_dn -1.23%, limit_dn
--  -1.06% against break_up +1.12%, sharp_up +1.05%. The day ledger's
--  total-article z is a same-day index-volatility reader (r 0.33 with
--  the index's absolute move; z >= 3 days average 2.58%, a >= 2% move
--  74% of the time).
--  Underlying returns are NOT stored — join stats.industry_basic_stats
--  (pool_size 'all') on (industry_id, date), stats.v_index_daily for the
--  market-state / theme topics' index.
--
--  Writer: text.news_topics (incremental by missing trading day with a
--  grace tail; --force truncates and rebuilds). ALL INSERTs are in
--  Python — no INSERT SQL in this file.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each trading day's keyword presence per news topic — an industry, a market-state word family or a macro theme — with the increment against the topic's own trailing baseline (the trending signal), the talk direction inside the topic's articles, and how many topics trend together.
-- tags: trending topics, 热门话题, 热点, keyword presence, 关键词词频, news attention, 新闻关注度, topic burst, 突发话题, industry news, 行业新闻, market state words, 市场描述, macro theme, 宏观主题, text metrics, 文本指标, reference, 参考


CREATE TABLE IF NOT EXISTS text.news_topic_presence (
    date          DATE                   NOT NULL,  -- trading day the row speaks for (weekend/holiday articles roll forward to the next trading day)
    topic_kind    SMALLINT               NOT NULL,  -- label code (static.label_dim 'news_topic_kind'): 0=industry 1=market_state 2=theme
    industry_id   TEXT,                             -- topic_kind 0 only: the keyword-mapped industry_id; NULL otherwise
    category_code SMALLINT,                        -- topic_kind 1: 'kw_market' code; topic_kind 2: 'kw_theme' code; NULL for industry topics
    n_articles    INTEGER                NOT NULL,  -- distinct articles (digested, non-fake, non-blocked origin) mentioning ANY of the topic's keywords
    n_mentions    INTEGER                NOT NULL,  -- total occurrences of the topic's keywords across those articles
    n_keywords    INTEGER                NOT NULL,  -- distinct topic keywords that fired (how many different words carry the topic)
    share         DOUBLE PRECISION,                 -- n_articles / the day's articles (text.news_topic_days.n_articles): the topic's share of the day's talk
    base_articles DOUBLE PRECISION,                 -- mean n_articles over the trailing 60 trading days, the day itself excluded (min 20 covered days)
    z             DOUBLE PRECISION,                 -- the PRESENCE INCREMENT: (sqrt(n) - trailing mean)/sd on the sqrt-count scale, day excluded, sd floored at 0.35
    share_z       DOUBLE PRECISION,                 -- the same z on the topic's SHARE of the day's talk (sd floored at 0.05) — which topics stand out TODAY
    trend_level   SMALLINT               NOT NULL,  -- label code (static.label_dim 'news_trend_level'): 0=none 1=elevated 2=burst 3=strong
    streak_days   INTEGER                NOT NULL,  -- consecutive trading days at trend_level >= 2 through this day (0 below burst)
    n_up_articles INTEGER,                          -- industry topics only: the topic's articles that also carry an up-family kw_market keyword
    n_dn_articles INTEGER,                          -- industry topics only: the topic's articles that also carry a down-family kw_market keyword
    -- Row identity (below) is the COALESCE unique index, NOT a PRIMARY
    -- KEY: a topic's identity is its industry_id OR its category code,
    -- and a PK column may not be NULL.
    CONSTRAINT ck_news_topic_presence_target CHECK (
        (topic_kind = 0 AND industry_id IS NOT NULL AND category_code IS NULL) OR
        (topic_kind IN (1, 2) AND industry_id IS NULL AND category_code IS NOT NULL))
);

-- One row per (trading day, topic): the topic's identity is its
-- industry_id (kind 0) or its category_code (kinds 1-2) — the same
-- COALESCE flattening static.keyword_maps uses. Leads with date: the
-- day's trending list reads it as an index-ordered range.
CREATE UNIQUE INDEX IF NOT EXISTS uq_news_topic_presence_topic
    ON text.news_topic_presence (date, topic_kind,
                                 COALESCE(industry_id, category_code::TEXT));

-- One topic's history (the series read): the topic's rows by date.
CREATE INDEX IF NOT EXISTS ix_news_topic_presence_topic_date
    ON text.news_topic_presence (topic_kind, industry_id, category_code, date);

COMMENT ON TABLE text.news_topic_presence IS
  'The daily keyword-presence panel per topic — one row per (trading day, '
  'topic): how many digested, non-fake, non-blocked articles mention the '
  'topic''s keywords (static.keyword_maps — the explicit keyword -> '
  'category map), the increment against the topic''s own trailing 60-day '
  'baseline (z), its share of the day''s talk, the trend level and '
  'streak, and the up-talk / down-talk inside the topic''s articles. A '
  'SAME-DAY reader of the topic''s underlying (on burst days the '
  'industry''s average absolute move is 2.25% vs 1.20% on other days, a '
  '>= 2% move 34.2% vs 13.8% — verified on this table 2026-12-13) with '
  'NO forward relation: a trending reading, never a forecast. Source of '
  'record: the text.news_topics pipeline — rows land only via its '
  'inserts after the per-day purge.';

COMMENT ON COLUMN text.news_topic_presence.date IS
  'The trading day the row speaks for. Articles publish on calendar '
  'dates; a weekend/holiday article rolls FORWARD to the next SSE '
  'Composite trading day (its information is first tradable there).';

COMMENT ON COLUMN text.news_topic_presence.topic_kind IS
  'The topic family, as its static.label_dim (''news_topic_kind'') '
  'SMALLINT code: 0 = industry (the keywords mapped to one '
  'stats.sec_classification industry_id), 1 = market_state (a '
  'market-state word family — kw_market), 2 = theme (a macro-policy '
  'theme — kw_theme).';

COMMENT ON COLUMN text.news_topic_presence.industry_id IS
  'topic_kind 0 only: the industry the topic''s keywords map to '
  '(static.keyword_maps.industry_id — the canonical sec_classification '
  'id, so it joins stats.industry_basic_stats / stats.sec_classification '
  'without mapping). NULL for market-state and theme topics (identity '
  'columns stay TEXT — the standing exception).';

COMMENT ON COLUMN text.news_topic_presence.category_code IS
  'Sub-type selected by topic_kind (static.label_dim): the '
  '''kw_market'' code when topic_kind = 1 (0=px_up 1=px_dn 2=sharp_up '
  '3=sharp_dn 4=gap_up 5=gap_dn 6=limit_up 7=limit_dn 8=rebound '
  '9=pullback 10=vol_up 11=vol_dn 12=divergence 13=bullish 14=bearish '
  '15=volatile 16=mood 17=position 18=break_up 19=break_dn), the '
  '''kw_theme'' code when topic_kind = 2 (0=economy 1=monetary 2=fiscal '
  '3=trade 4=reform 5=employment 6=environment 7=demographic '
  '8=investment 9=consumption_macro 10=prices 11=industrial_policy '
  '12=financial_stability). NULL for industry topics.';

COMMENT ON COLUMN text.news_topic_presence.n_articles IS
  'Distinct articles (digested, non-fake, non-blocked origin) mentioning '
  'ANY of the topic''s keywords that trading day. THE reliability key '
  'next to z: a z on 1-2 articles is noise — the trend levels carry '
  'article floors for that reason. An article counts for EVERY topic its '
  'keywords map to, never only for its own industry tag.';

COMMENT ON COLUMN text.news_topic_presence.n_mentions IS
  'Total occurrences (SUM of text.news_keywords.count) of the topic''s '
  'keywords across those articles.';

COMMENT ON COLUMN text.news_topic_presence.n_keywords IS
  'How many DIFFERENT keywords of the topic fired that day — a topic '
  'carried by many words is a broader story than one carried by a '
  'single phrase.';

COMMENT ON COLUMN text.news_topic_presence.share IS
  'n_articles / the day''s articles (text.news_topic_days.n_articles): '
  'the topic''s share of the day''s talk. NULL on a day with no '
  'articles.';

COMMENT ON COLUMN text.news_topic_presence.base_articles IS
  'The topic''s expected count: mean n_articles over the trailing 60 '
  'trading days with the day itself excluded (min 20 covered days). '
  'NULL before the window fills.';

COMMENT ON COLUMN text.news_topic_presence.z IS
  'THE PRESENCE INCREMENT: (sqrt(n_articles) - trailing-60-trading-day '
  'mean) / sd of the sqrt-count scale, the day itself excluded (min 20 '
  'covered days), the sd floored at 0.35 — a Poisson-scaled z, stable on '
  'the small counts a topic-day carries. A SAME-DAY, MAGNITUDE-ONLY '
  'reader of the topic''s underlying (r 0.125 with the industry''s '
  'absolute move; burst day 2.25% vs 1.20%, a >= 2% move 34.2% vs '
  '13.8%; monotone 1.16% below z 1 to 2.43% at z >= 3) with no forward '
  'relation.';

COMMENT ON COLUMN text.news_topic_presence.share_z IS
  'The same trailing z on the topic''s SHARE of the day''s talk (sd '
  'floored at 0.05). The day''s total article count is itself a same-day '
  'volatility proxy (r 0.33 with the index''s absolute move), so z '
  'carries the market-wide attention surge and share_z answers which '
  'topics stand out RELATIVE to the day''s other talk. The measured link '
  'to the underlying''s move is weaker than z''s (r 0.07, flat above z '
  '1.5) — the trend level reads z.';

COMMENT ON COLUMN text.news_topic_presence.trend_level IS
  'The topic''s trend level that day, as its static.label_dim '
  '(''news_trend_level'') SMALLINT code: 0 none; 1 elevated (z >= 1.5 '
  'and n_articles >= 2); 2 burst (z >= 2 and n_articles >= 3); 3 strong '
  '(z >= 3 and n_articles >= 5). The mean same-day move of the '
  'underlying rises with the level (1.22% overall; 1.85% / 2.25% / '
  '3.07%; a >= 2% move 14.2% / 28.0% / 34.2% / 43.6%).';

COMMENT ON COLUMN text.news_topic_presence.streak_days IS
  'Consecutive trading days at trend_level >= 2 through this day (0 '
  'when the day is below burst). 88% of bursts last one day, but a burst '
  'day makes another one tomorrow 7.7x more likely than base (15.1% vs '
  '2.0%).';

COMMENT ON COLUMN text.news_topic_presence.n_up_articles IS
  'Industry topics only (NULL otherwise): the topic''s articles that '
  'also carry a SHARP up price-event kw_market keyword (sharp_up / '
  'gap_up / break_up — 大涨, 暴涨, 高开, 突破 …). The plain 上涨 / '
  '反弹 families are left out on purpose: they sit in 4 of 5 articles '
  'and carry no sign. On burst days the up / down balance reads the '
  'move''s direction (r 0.32 with the signed same-day return; a burst '
  'leaning up by >= 2 articles averages +1.66%, one leaning down '
  '-2.02%).';

COMMENT ON COLUMN text.news_topic_presence.n_dn_articles IS
  'Industry topics only (NULL otherwise): the topic''s articles that '
  'also carry a SHARP down price-event kw_market keyword (sharp_dn / '
  'gap_dn / break_dn — 大跌, 跳水, 低开, 跌破 …). See n_up_articles.';
