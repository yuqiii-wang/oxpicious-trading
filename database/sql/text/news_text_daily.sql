-- ============================================================================
--  Table: text.news_text_daily — the daily news-text sentiment panel
--
--  ONE row per (date, scope_kind, scope_code, source_class): the
--  market's daily news mood and how it maps to the SSE Composite
--  (000001), read from the digested articles ABOUT the market.
--
--  Produced scope (static.label_dim 'news_scope_kind' code 0):
--    0 market — the articles the digestion flags is_market = true
--               (about the market), non-fake (is_fake_news false) and
--               from a non-blocked origin (text.news_providers.
--               is_blocked false), rolled FORWARD to the SSE Composite
--               trading calendar. Codes 1 market_recap / 2 industry /
--               3 sector are LEGACY rows of the 2026-11 panel — no
--               longer produced since 2026-12-12, kept unread.
--
--  Source classes (static.label_dim 'news_source_class'), one row each
--  per trading day — the market link is NOT the same across classes
--  (2026-12-12 study, 2023+ same-day r with the index return): it lives
--  in the SOCIAL class (0.66, 55% of the articles), is weak on the WEB
--  class (0.14, 15%) and absent on the OFFICIAL class (0.02, 29%), so
--  the classes are stored apart and never blended into one number:
--    0 all      — every class together
--    1 social   — provider_type social_media
--    2 official — provider_type prc_gov
--    3 web      — provider_type web / ai_digest / other
--
--  What the panel measures (2026-12-12 study on this corpus, 2023+):
--    * sent_level is a COINCIDENT reader of the market — it co-moves
--      with the SAME-DAY index return (r 0.61 over all classes, 0.69 on
--      the social class) and has no relation to the next day's (|r| <
--      0.05 at 1-20d). A mood reading, never a direction call; about a
--      quarter of its variance echoes the previous days' returns.
--    * the reading is only as good as the day's sample: same-day r is
--      0.02 on days with 1-3 scored articles, 0.17 at 4-7, ~0.45 from 8
--      — read n_scored next to the level.
--    * kw_tone_z (the keyword cross-check) co-moves the same day
--      (r 0.56) and carries no forward relation either.
--  Index returns are NOT stored — join stats.v_index_daily on
--  (scope_code, date).
--
--  Writer: text.news_text_daily (incremental by missing date with a
--  15-day grace tail; --force purges scope_kind 0 and rebuilds it — the
--  legacy rows of the other kinds stay). ALL INSERTs are in Python — no
--  INSERT SQL in this file.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Each day's news mood about the market per source class (all / social media / official / web) — the LLM-read sentiment level, its trailing z and ewm lines, and the keyword tone cross-check — a same-day reading of the index, not a forecast.
-- tags: news sentiment, 新闻情绪, market sentiment, 市场情绪, investor mood, 情绪状态, social media sentiment, 社交媒体情绪, official media tone, 官媒基调, text metrics, 文本指标, sentiment index, 情绪指数, same-day reading, reference, 参考


CREATE TABLE IF NOT EXISTS text.news_text_daily (
    date          DATE                   NOT NULL,  -- trading day the row speaks for (weekend/holiday articles roll forward to the next trading day)
    scope_kind    SMALLINT               NOT NULL,  -- label code (static.label_dim 'news_scope_kind'): 0=market (produced); 1 market_recap / 2 industry / 3 sector = legacy rows, no longer produced
    scope_code    TEXT                   NOT NULL,  -- the scope's return index: '000001' (SSE Composite)
    source_class  SMALLINT               NOT NULL,  -- label code (static.label_dim 'news_source_class'): 0=all 1=social 2=official 3=web
    n_scored      INTEGER                NOT NULL,  -- scored articles (about the market, non-fake, non-blocked origin) entering the level
    sent_level    DOUBLE PRECISION,                 -- mean LLM sentiment_level [-5,+5] of the day's scored articles; NULL when n_scored = 0
    sent_z        DOUBLE PRECISION,                 -- (level - trailing-60-trading-day mean)/std, min 10 obs; a flat history reads 0
    sent_ema3     DOUBLE PRECISION,                 -- ewm(sent_z, halflife 3, ignore_na) — the shock line
    sent_ema10    DOUBLE PRECISION,                 -- ewm(sent_z, halflife 10, ignore_na) — the persistent line
    sent_delta    DOUBLE PRECISION,                 -- level day-over-day change
    kw_tone_z     DOUBLE PRECISION,                 -- keyword tone z — only the (scope 0, source_class 0) rows carry it; NULL elsewhere
    CONSTRAINT pk_news_text_daily PRIMARY KEY (date, scope_kind, scope_code, source_class)
);

COMMENT ON TABLE text.news_text_daily IS
  'The daily news-text sentiment panel — one row per (trading day, '
  'scope, source class): the mean LLM sentiment of the articles about '
  'the market, its trailing z, the ewm halflife-3/10 lines and the day '
  'change, plus the keyword tone cross-check on the base row. A '
  'COINCIDENT reader of the index (same-day r 0.61 all classes / 0.69 '
  'social, 2026-12-12 study) with no forward relation — a mood reading, '
  'never a direction call. Source of record: the text.news_text_daily '
  'pipeline — rows land only via its upserts.';

COMMENT ON COLUMN text.news_text_daily.date IS
  'The trading day the row speaks for. Articles publish on calendar '
  'dates; a weekend/holiday article rolls FORWARD to the next SSE '
  'trading day (its information is first tradable there — T+1 '
  'compatible).';

COMMENT ON COLUMN text.news_text_daily.scope_kind IS
  'The scope family, as its static.label_dim (''news_scope_kind'') '
  'SMALLINT code: 0 = the market scope (the digested articles ABOUT the '
  'market — is_market true, non-fake, non-blocked origin — vs the SSE '
  'Composite). 1 market_recap / 2 industry / 3 sector are LEGACY rows '
  'of the 2026-11 panel, no longer produced since 2026-12-12.';

COMMENT ON COLUMN text.news_text_daily.scope_code IS
  'The scope''s return index: ''000001'' (SSE Composite) — index '
  'returns join stats.v_index_daily on it (identity columns stay TEXT '
  '— the standing exception).';

COMMENT ON COLUMN text.news_text_daily.source_class IS
  'The source class, as its static.label_dim (''news_source_class'') '
  'SMALLINT code: 0 = all, 1 = social (provider_type social_media), '
  '2 = official (provider_type prc_gov), 3 = web (provider_type web / '
  'ai_digest / other). The market link differs by class — same-day r '
  '0.66 social / 0.14 web / 0.02 official (2023+) — so each class has '
  'its own row and the classes are never blended.';

COMMENT ON COLUMN text.news_text_daily.n_scored IS
  'The scored articles the level rests on. THE reliability key: '
  'same-day r with the index return is 0.02 on days with 1-3 scored '
  'articles, 0.17 at 4-7 and ~0.45 from 8 (2023+) — read the level '
  'together with this count.';

COMMENT ON COLUMN text.news_text_daily.sent_level IS
  'The mean LLM sentiment_level [-5,+5] of the day''s scored articles '
  '(text.news_digestions.sentiment_level — the jev digestion; the '
  'lexicon blend and the disagreement down-weighting were dropped '
  '2026-12-12: the lexicon adds no market information next to the LLM '
  'read). NULL only on a day with zero scored articles. A same-day '
  'reading of the market — state, not a direction call.';

COMMENT ON COLUMN text.news_text_daily.sent_z IS
  '(level - trailing-60-trading-day mean) / std with the day inside '
  'its own window, min 10 obs; a flat trailing history reads NEUTRAL '
  '0, not a hole.';

COMMENT ON COLUMN text.news_text_daily.sent_ema3 IS
  'The shock line: ewm of sent_z with halflife 3 trading days (NaN '
  'days skipped).';

COMMENT ON COLUMN text.news_text_daily.sent_ema10 IS
  'The persistent mood line: ewm of sent_z with halflife 10 trading '
  'days (NaN days skipped). Its own history is narrow (sd ~0.3): read '
  'it against its OWN quantiles, not the ±0.5 / ±1 z cuts.';

COMMENT ON COLUMN text.news_text_daily.sent_delta IS
  'The level''s day-over-day change (NULL after a day with no reading).';

COMMENT ON COLUMN text.news_text_daily.kw_tone_z IS
  'The keyword tone cross-check: sign(t) * log1p(|t|) of t = up-family '
  'minus down-family kw_market mentions (px_up / sharp_up / rebound vs '
  'px_dn / sharp_dn / pullback / break_dn), mentions of non-trading '
  'days rolled forward like the articles, trailing-60-trading-day z '
  '(min 10 obs). An independent of-the-words cross-check on the LLM '
  'read — same-day r 0.56 with the index return, no forward relation. '
  'Only the (scope 0, source_class 0) rows carry it.';
