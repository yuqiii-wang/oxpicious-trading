-- ============================================================================
--  LLM news digestions
--  Table: text.news_digestions — one LLM digestion per article: a summary,
--  a sentiment_level score in [-5, 5], its jev component reads
--  (P利好 / P利空 / intensity), jev verdicts (each the read p_* + its
--  bool is_*): market STIMULUS, market RELEVANCE, INDUSTRY relevance and
--  FUNDING inflow, the policy IMPORTANCE rank (importance_score raw +
--  importance_rank rounded), a discourse category, a fake-news verdict,
--  and the model that produced it.
--
--  One row per news_id (PK = news_id): a re-digestion with a newer model
--  UPSERTs over the old row rather than keeping history. industry_id and
--  date are denormalized from text.news (same pattern as text.news_keywords)
--  so industry/day-level sentiment queries don't need the news join.
--
--  Components: the jev path (llm_agents.news_digestions.jev_digest) reads
--  direction as the difference of two noul probabilities and magnitude as
--  an expected intensity level, then composes
--  sentiment_level = (p_bullish − p_bearish) · 5 ·
--                    (0.35 + 0.65 · intensity_score/3).
--  The components are stored alongside the product (RavenPack-style
--  orthogonal fields) so aggregations can weight/aggregate them
--  independently and the composition can be recalibrated without
--  re-digesting. NULL for the generative chat path (glm) and legacy rows
--  not yet re-digested.
-- ============================================================================
-- kg entity (ns0 db_semantics_tables reads the payload below):
-- description: Per-article LLM digestion — a summary, a sentiment score with its jev component reads (bullish/bearish probabilities and impact-intensity level), jev verdicts (market relevance, market stimulus, industry relevance, funding inflow), a policy-importance rank (jev score read, 普通/部委级/中央级), a discourse category and a fake-news verdict for each piece.
-- tags: digestion, 摘要, llm, sentiment, 情绪, fake news, 假新闻, category, 类别, discussion, 讨论, statement, 断言, news, 新闻, 利好, 利空, 强度, intensity, market relevant, 市场相关, relevance, 相关性, market news, 财经新闻, investor discussion, 投资者讨论, 行情复盘, 后市讨论, stimulus, 刺激, market stimulus, 市场刺激, catalyst, 催化剂, market impact, 市场影响, event news, 事件性新闻, industry relevant, 行业相关, industry news, 行业新闻, industry discussion, 行业讨论, sector, 板块, sector news, funding, 资金, funding inflow, 资金流入, new capital, 增量资金, state backed funds, 国家队, importance, 重要性, importance rank, 重要性等级, policy importance, 政策重要性, central level, 中央级, ministry level, 部委级, central economic work conference, 中央经济工作会议


CREATE TABLE IF NOT EXISTS text.news_digestions (
    news_id         BIGINT            NOT NULL,   -- parent article (text.news)
    date            DATE              NOT NULL,   -- denormalized from text.news
    industry_id     TEXT,                         -- denormalized from text.news
    summary         TEXT              NOT NULL,   -- LLM digestion of the article
    sentiment_level DOUBLE PRECISION,             -- LLM sentiment score, [-5, 5]
    p_bullish       DOUBLE PRECISION,             -- jev noul read: P(利好) in [0, 1]
    p_bearish       DOUBLE PRECISION,             -- jev noul read: P(利空) in [0, 1]
    intensity_score DOUBLE PRECISION,             -- jev score read: expected level 0..3 over [忽略, 轻微, 明显, 重大]
    p_stimulus      DOUBLE PRECISION,             -- jev noul read: P(可能刺激市场的实质性内容) in [0, 1]; NULL = not yet read
    p_market        DOUBLE PRECISION,             -- jev noul read: P(财经新闻或投资者讨论) in [0, 1]; NULL = not yet read
    p_industry      DOUBLE PRECISION,             -- jev noul read: P(行业新闻或行业讨论) in [0, 1]; NULL = not yet read
    p_funding       DOUBLE PRECISION,             -- jev noul read: P(明确表明有新增资金将要流入) in [0, 1]; NULL = not read (below the keyword gate or not yet read)
    importance_score DOUBLE PRECISION,            -- jev score read: expected level 0..2 over [普通, 部委级, 中央级]; NULL = not read (below the keyword gate or not yet read)
    importance_rank SMALLINT,                     -- label code (static.label_dim 'news_importance'): 0 general 1 ministry 2 central; NULL = not read / read below the official-policy bar
    category        SMALLINT          NOT NULL DEFAULT 99,   -- label code (static.label_dim 'news_category'): 0 discussion 1 analysis 2 opinion 3 statement 99 other
    is_fake_news    BOOLEAN           NOT NULL DEFAULT false,   -- fake-news detector verdict (disingenuous tomorrow-question)
    is_stimulus     BOOLEAN           NOT NULL DEFAULT false,   -- jev noul verdict: the article carries content that could stimulate some industry's market
    is_market       BOOLEAN           NOT NULL DEFAULT false,   -- jev noul verdict: the article is ABOUT the market (news, analysis, forum discussion)
    is_industry     BOOLEAN           NOT NULL DEFAULT false,   -- jev noul verdict: a specific industry / sector (or its companies) is the article's subject
    is_funding      BOOLEAN           NOT NULL DEFAULT false,   -- jev noul verdict: the article EXPLICITLY reports new capital about to flow in (state-backed funds investing an industry, increases, market-entry arrangements)
    llm_model       TEXT,                         -- model that produced the digestion
    created_at      TIMESTAMPTZ       NOT NULL DEFAULT now(),
    search_tsv      TSVECTOR,                     -- weighted full-text search vector: summary B

    CONSTRAINT pk_news_digestions PRIMARY KEY (news_id),
    CONSTRAINT fk_news_digestions_news FOREIGN KEY (news_id)
        REFERENCES text.news (news_id),
    CONSTRAINT ck_news_digestions_sentiment
        CHECK (sentiment_level IS NULL OR
               sentiment_level >= -5 AND sentiment_level <= 5),
    CONSTRAINT ck_news_digestions_reads
        CHECK ((p_bullish IS NULL OR p_bullish BETWEEN 0 AND 1) AND
               (p_bearish IS NULL OR p_bearish BETWEEN 0 AND 1) AND
               (intensity_score IS NULL OR intensity_score BETWEEN 0 AND 3) AND
               (p_stimulus IS NULL OR p_stimulus BETWEEN 0 AND 1) AND
               (p_market IS NULL OR p_market BETWEEN 0 AND 1) AND
               (p_industry IS NULL OR p_industry BETWEEN 0 AND 1) AND
               (p_funding IS NULL OR p_funding BETWEEN 0 AND 1) AND
               (importance_score IS NULL OR importance_score BETWEEN 0 AND 2)),
    CONSTRAINT ck_news_digestions_rank
        CHECK (importance_rank IS NULL OR
               importance_rank BETWEEN 0 AND 2)
);

-- Industry/day sentiment rolls and UI nav (mirrors ix_news_industry_date).
CREATE INDEX IF NOT EXISTS ix_news_digestions_industry_date
    ON text.news_digestions (industry_id, date DESC);

-- Weighted full-text search — same contract as
-- text.news.search_tsv (the query must be segmented the same way).
CREATE INDEX IF NOT EXISTS ix_news_digestions_search_tsv_gin
    ON text.news_digestions USING gin (search_tsv);

COMMENT ON COLUMN text.news_digestions.news_id IS
  'Parent article in text.news. Primary key: one digestion per article; '
  're-digesting an article with a newer model overwrites its row.';

COMMENT ON COLUMN text.news_digestions.date IS
  'The article''s date, denormalized from text.news for join convenience '
  '(same pattern as text.news_keywords.date).';

COMMENT ON COLUMN text.news_digestions.industry_id IS
  'The article''s industry tag, denormalized from text.news.';

COMMENT ON COLUMN text.news_digestions.sentiment_level IS
  'LLM-assigned sentiment score in [-5, 5] (-5 = most negative, +5 = most '
  'positive, 0 = neutral). NULL when the digestion produced no score. '
  'Guarded by ck_news_digestions_sentiment. For the jev path this is the '
  'COMPOSED value (p_bullish − p_bearish) · 5 · (0.35 + 0.65 · '
  'intensity_score/3); the chat path scores it directly.';

COMMENT ON COLUMN text.news_digestions.p_bullish IS
  'Jev (onejev-1.6-4b) noul read: P(该新闻对相关行业构成利好), in [0, 1]. '
  'One component of sentiment_level (see the composition in the table '
  'banner). NULL for the generative chat path (glm) and legacy rows not '
  'yet re-digested with the components. Guarded by '
  'ck_news_digestions_reads.';

COMMENT ON COLUMN text.news_digestions.p_bearish IS
  'Jev (onejev-1.6-4b) noul read: P(该新闻对相关行业构成利空), in [0, 1]. '
  'Direction = p_bullish − p_bearish (the difference of two independent '
  'yes/no reads). NULL for the chat path / legacy rows. Guarded by '
  'ck_news_digestions_reads.';

COMMENT ON COLUMN text.news_digestions.intensity_score IS
  'Jev score read over the 4-level impact-intensity criteria '
  '[忽略, 轻微, 明显, 重大]: the expected 0-based level in [0, 3] with '
  'per-level probabilities server-side. Magnitude scaling of '
  'sentiment_level. NULL for the chat path / legacy rows. Guarded by '
  'ck_news_digestions_reads.';

COMMENT ON COLUMN text.news_digestions.category IS
  'Discourse category of the article — the fake-news detector''s '
  'classification lane, a Jev (System One) read over source + title + '
  'content (llm_agents.news_digestions.fake_news). Decodes via '
  'static.label_dim ''news_category'': 0 discussion = asks / invites '
  'discussion (most zhihu items), 1 analysis = evidence-based market '
  'analysis, 2 opinion = personal stance without a definite call, '
  '3 statement = an EXPLICIT directional call (明天涨) — the only category '
  'the fake verdict builds on, 99 other = read not confident (also the '
  'pre-column default legacy rows carry).';

COMMENT ON COLUMN text.news_digestions.is_fake_news IS
  'Fake-news detector verdict (true = flagged fake), written by the '
  'digestion pipeline''s fake_news detector alongside the category read. '
  'The implemented rule is the DISINGENUOUS TOMORROW-QUESTION: the title '
  'asks about the next day''s move (明天怎么走？) while earlier items of '
  'the same origin (author when captured, else source) within the '
  'detector''s lookback window already made EXPLICIT directional '
  'statements — opinions/sentiments never trigger it, only statements.';

COMMENT ON COLUMN text.news_digestions.p_stimulus IS
  'Jev (onejev-1.6-4b) noul read: P(该新闻包含可能刺激市场的实质性内容), '
  'in [0, 1] — asked alongside the sentiment questions over the same fact '
  'state (llm_agents.news_digestions.jev_digest). NULL = NOT YET READ by '
  'jev (the resumable backfill queue: backfill-verdicts reads every row '
  'with a NULL here); the generative chat path leaves it NULL until that '
  'backfill. Guarded by ck_news_digestions_reads.';

COMMENT ON COLUMN text.news_digestions.p_market IS
  'Jev (onejev-1.6-4b) noul read: P(该文属于财经新闻或投资者讨论), '
  'in [0, 1] — the market-RELEVANCE read, asked alongside the sentiment '
  'questions over the same fact state '
  '(llm_agents.news_digestions.jev_digest). NULL = NOT YET READ by jev '
  '(the resumable backfill queue: backfill-verdicts reads every row '
  'with a NULL here); the generative chat path leaves it NULL until that '
  'backfill. Guarded by ck_news_digestions_reads.';

COMMENT ON COLUMN text.news_digestions.is_stimulus IS
  'Market-stimulus verdict (true = the article carries concrete content '
  'that could stimulate some industry''s market — a policy measure, a '
  'data release, a regulatory action, a company''s material change, a '
  'major price move, an industry-reshaping tech or product event — vs '
  'ceremonial reporting: statesmen''s meetings, greetings, party-building, '
  'administrative trivia, event-free commentary). = p_stimulus >= the '
  'engine''s gate (STIMULUS_MIN_P 0.23, calibrated 2026-12-07 on a '
  'hand-labeled anchor sample + a held-out pattern sample: ceremonial '
  'items read ~0.09-0.22, stimulus mostly above — NOT the 0.5 noise '
  'floor, this proposition''s probabilities are compressed). A jev-only '
  'verdict: the generative chat path leaves it false / unread until the '
  'backfill. Feeds the News page''s stimulus filter.';

COMMENT ON COLUMN text.news_digestions.is_market IS
  'Market-relevance verdict (true = the article is ABOUT the market: '
  'financial-market news and analysis, policy documents and data '
  'releases, industry and company developments, AND investor '
  'discussions — 行情复盘 / 后市讨论 / 问答; vs ceremonial reporting, '
  'administrative and off-market content). The RELEVANCE twin of '
  'is_stimulus (the CATALYST test): a daily market recap is '
  'market-relevant without being a stimulus. = p_market >= MARKET_MIN_P '
  '0.40 (calibrated 2026-12-07 on a hand-labeled anchor sample + a '
  'held-out pattern sample: daily recaps 120/120 kept, purely '
  'ceremonial items mostly below 0.25). A jev-only verdict: the '
  'generative chat path leaves it false / unread until the backfill. '
  'Feeds the News page''s market-relevant filter.';

COMMENT ON COLUMN text.news_digestions.p_industry IS
  'Jev (onejev-1.6-4b) noul read: P(该文属于行业新闻或行业讨论), in '
  '[0, 1] — the INDUSTRY-relevance read, asked alongside the sentiment '
  'questions but on a copy of the fact state WITHOUT the article''s '
  'industry tag (the tag is the classifier''s guess — the very thing '
  'this read checks; with it in the state short market flashes read '
  '0.68, 0.19 blanked; llm_agents.news_digestions.jev_digest '
  'VerdictRead.drop_state_fields). NULL = NOT YET READ by jev (the '
  'resumable backfill queue: backfill-verdicts reads every row '
  'with a NULL here); the generative chat path leaves it NULL until that '
  'backfill. Guarded by ck_news_digestions_reads.';

COMMENT ON COLUMN text.news_digestions.p_funding IS
  'Jev (onejev-1.6-4b) noul read: P(该新闻明确表明有新增资金将要流入), in '
  '[0, 1] — the FUNDING-inflow read: explicit new-capital content '
  '(state-backed or government-guidance funds investing an industry — '
  '国家大基金 / 国调基金 / 险资 / 社保基金 / 汇金, central increases, '
  'industry funds being set up and funded, companies'' funded expansions '
  'or material acquisitions, and explicit market-entry arrangements — '
  '增量资金入市), vs ordinary market talk that never names new money. '
  'KEYWORD-GATED (2026-12-07, user-directed init filter): the read runs '
  'ONLY on articles whose title/content match a static.keyword_maps row '
  'of category_type ''funding'' — articles below the gate stay NULL '
  'forever (never queued by the backfill; widening the vocabulary '
  'admits them on the next backfill). The generative chat path leaves '
  'it NULL until that backfill. Guarded by ck_news_digestions_reads.';

COMMENT ON COLUMN text.news_digestions.is_funding IS
  'Funding-inflow verdict (true = the article EXPLICITLY reports new '
  'capital about to flow — state-backed / government-guidance funds '
  'investing a specific industry, central Huijin / insurance / social-'
  'security increases, an industry fund''s funded launch, a company''s '
  'funded expansion or material acquisition, an explicit market-entry '
  'arrangement — vs market commentary that never names new money). '
  '= p_funding >= the engine''s gate (FUNDING_MIN_P, '
  'llm_agents.news_digestions.jev_digest). A jev-only verdict behind '
  'the funding keyword gate: the generative chat path leaves it false / '
  'unread until the backfill, and articles below the keyword gate stay '
  'false with p_funding NULL (not read). Feeds the News page''s '
  'funding-inflow filter and the AI page''s per-QA funding-ref count.';

COMMENT ON COLUMN text.news_digestions.importance_score IS
  'Jev (onejev-1.6-4b) score read over the 3-level policy-importance '
  'criteria [普通, 部委级, 中央级]: the expected 0-based level in [0, 2] '
  'with per-level probabilities server-side — the RAW component of '
  'importance_rank (its importance_rank_of threshold map). 中央级 = the '
  'top-tier official '
  'meetings and top-leadership economic statements (中央经济工作会议, '
  '政治局会议, 中央财经委员会, 国务院常务会议 on the economy, 重大刺激 '
  '政策); 部委级 = concrete policy moves by the economic ministries '
  '(央行 / 发改委 / 财政部 / 证监会 …); 普通 = ordinary market '
  'information. KEYWORD-GATED like p_funding: the read runs ONLY on '
  'articles matching a static.keyword_maps row of category_type '
  '''official''. NULL = NOT YET READ (the resumable backfill queue) or '
  'below the gate. Guarded by ck_news_digestions_reads.';

COMMENT ON COLUMN text.news_digestions.importance_rank IS
  'Policy-importance rank of the article, as its static.label_dim '
  '(''news_importance'') SMALLINT code: 0 general = ordinary market '
  'information, 1 ministry = concrete policy moves by the economic '
  'ministries (央行 / 发改委 / 财政部 / 证监会 / 金融监管总局 …), '
  '2 central = the top-tier official meetings and top-leadership '
  'economic statements (中央经济工作会议 — the canonical example — '
  '政治局会议, 中央财经委员会, 国务院常务会议 on the economy, 重大刺激 '
  '政策). = importance_rank_of(importance_score) — the calibrated '
  'threshold map (probe_gates_anchor 2026-12-07: 国常会-class anchors '
  'read 1.70-1.90, ministry items ~0.7-1.3, recaps <= 0.86; breaks at '
  '1.0 / 1.5) — applied at write time '
  '(llm_agents.news_digestions.jev_digest); NULL = the read has not run '
  '(below the official keyword gate, or not yet read — the backfill '
  'queue''s marker) — NULL is NOT "unimportant", it is "not ranked". '
  'Feeds the News page''s important-news filter (rank >= 1) and the AI '
  'page''s per-QA max-ref importance. Guarded by ck_news_digestions_rank.';

COMMENT ON COLUMN text.news_digestions.is_industry IS
  'Industry-relevance verdict (true = a specific industry / sector / 板块 '
  'or the companies in it IS the article''s subject — real-economy '
  'industry news: operations, products and technology, supply-demand, '
  'prices, industry policy — AND investor / practitioner / netizen '
  'discussion of the sector, its stocks and its technology, in news and '
  'forum registers alike. Rejected: market-wide pieces — index, breadth, '
  '大盘 recaps, even when they enumerate sectors — economy-wide macro '
  'and ceremonial reporting.) Cross-cuts both other verdicts (a sector '
  'recap is industry without being a stimulus; an industry event may '
  'carry no market framing). = p_industry >= INDUSTRY_MIN_P 0.40 '
  '(calibrated 2026-12-07 on the TAG-LESS state: 349 anchors — 84/101 '
  'industry kept, 5/184 non-industry through — plus six held-out bands: '
  'tech forum Q&A 117/120, real-economy industry news 35/41, market-wide '
  'recaps 9/120 through, macro 1/103). A jev-only verdict: the '
  'generative chat path leaves it false / unread until the backfill. '
  'Feeds the News page''s industry-relevant filter.';

COMMENT ON COLUMN text.news_digestions.search_tsv IS
  'Weighted search tsvector (simple config over segmented text): summary B. '
  'Same contract as text.news.search_tsv.';

COMMENT ON TABLE text.news_digestions IS
  'Per-article LLM digestion: summary + sentiment_level in [-5, 5] with '
  'its jev component reads (p_bullish / p_bearish / intensity_score) + '
  'jev verdicts — market stimulus (p_stimulus / is_stimulus), market '
  'relevance (p_market / is_market), industry relevance (p_industry / '
  'is_industry) and funding inflow (p_funding / is_funding) — + the '
  'policy-importance read (importance_score raw, importance_rank '
  'news_importance code) + discourse category (news_category) + '
  'fake-news verdict, linked to its text.news row by news_id. The '
  'funding and importance reads are keyword-gated (static.keyword_maps '
  'category_type funding / official — the user-directed init filter: '
  'below-gate articles stay unread). Populated by the LLM digestion '
  'pipeline, not by builds.text.';
