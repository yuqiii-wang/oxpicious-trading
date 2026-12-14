-- ============================================================================
--  analysis_insight_metrics.insight_templates + insight_page_docs seed —
--  'Text' tab (text).
--
--  Purpose-scoped slice of the registry (the sibling 01_ DDL carries the
--  table + the resolution contract). This file is the TAB'S source of
--  truth: applying it re-syncs the tab (DELETE its rows, INSERT these).
--  Rows are ordered by TRADING VALUE within each page (ordinal = the
--  Ask AI modal's display order — the most decision-relevant metric
--  first); template_id = analysis.text.<page>.<metric>.
--
--  The AI / news-corpus pages moved here from the Composites tab
--  (2026-11-29 — the UI Text tab split); re-keyed from
--  04_insight_templates_composites.sql, template_ids tab included.
--
--  DESCRIPTION STYLE (2026-10-27): every description is an AI-prompt
--  fragment — financial meaning, how to act, thresholds with rarity /
--  attention parentheses. No UI wording.
-- ============================================================================

DELETE FROM analysis_insight_metrics.insight_templates WHERE tab = 'text';

    -- market-sentiment-news · Market Sentiments News (市场情绪新闻) [scope=market]
    --
    -- NOT numerics: this page's ask audits the news CORPUS through the
    -- seeded keyword vocabulary (static.keyword_maps) — per day, how many
    -- TIMES each market-description keyword family's keywords OCCUR in
    -- text.news (下跌, 大跌, 上涨, 大涨, 放量, 缩量, 利空, 利好, … —
    -- every hit counts, 大涨 twice in one article = 2; negated hits
    -- 并未下跌 never count), resolved from the text.news_keyword_audit
    -- rollup's mentions column. The pairs are the read: 下跌 vs 上涨
    -- (tone split), 放量 vs 缩量 (participation), 利空 vs 利好 (headline
    -- tone); every metric carries its 10y rarity rank — a chatter burst
    -- into stretched price is positioning, not information. (Split
    -- 2026-11-01 from the former combined 'ai-market-sentiments' page —
    -- the AI Q&A side lives on 'ai-market-qa'; corrected from article
    -- breadth to keyword OCCURRENCES the same day.)
    INSERT INTO analysis_insight_metrics.insight_templates
    (template_id, tab, page, metric, label, unit, description, spec, ordinal)
    SELECT * FROM (VALUES
    ('analysis.text.market-sentiment-news.news_px_dn_occurrences', 'text', 'market-sentiment-news', 'news_px_dn_occurrences', 'Down-talk occurrences', '', 'Total occurrences of bearish price-talk keywords (下跌, 下降, 回落, 大跌, … — static.keyword_maps kw_market px_dn) across the day''s news corpus (text.news: zhihu recaps, gov policy, PBoC ops). Every hit counts — 大跌 twice in one article adds 2 — and negated hits (并未下跌) never do. The fear gauge: an occurrence burst into stretched-low price = capitulation-grade crowd (fade risk, rebound watch); >0.9 pct rank = fear crowding, contrarian attention. Read against up-talk and volume chatter: 放量下跌 is pressure releasing, 缩量下跌 grinds lower.', '{"scope": "market", "page_title": "Market Sentiments News (市场情绪新闻)", "source": {"kind": "table", "table": "text.news_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 1}}}'::jsonb, 0),
    ('analysis.text.market-sentiment-news.news_px_up_occurrences', 'text', 'market-sentiment-news', 'news_px_up_occurrences', 'Up-talk occurrences', '', 'Total occurrences of bullish price-talk keywords (上涨, 上升, 走强, 大涨, … — kw_market px_up): the greed/euphoria side of the corpus tone. A >0.9 pct-rank occurrence burst into stretched-high price = crowded chase (sell-strength discipline); up-talk fading while down-talk stays flat = apathy, not health.', '{"scope": "market", "page_title": "Market Sentiments News (市场情绪新闻)", "source": {"kind": "table", "table": "text.news_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 0}}}'::jsonb, 1),
    ('analysis.text.market-sentiment-news.news_vol_up_occurrences', 'text', 'market-sentiment-news', 'news_vol_up_occurrences', 'Vol-expansion occurrences', '', 'Occurrences of participation-EXPANSION keywords (放量, 增量资金, 天量, … — kw_market vol_up; house semantics: 成交额 share above its own MA, never absolute yuan). The engagement gauge: volume chatter alongside direction talk marks conviction (放量上涨 confirms, 放量下跌 releases); a vol_up burst on quiet price = stealth-accumulation watch.', '{"scope": "market", "page_title": "Market Sentiments News (市场情绪新闻)", "source": {"kind": "table", "table": "text.news_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 10}}}'::jsonb, 2),
    ('analysis.text.market-sentiment-news.news_vol_dn_occurrences', 'text', 'market-sentiment-news', 'news_vol_dn_occurrences', 'Vol-contraction occurrences', '', 'Occurrences of participation-CONTRACTION keywords (缩量, 地量, 成交萎缩, … — kw_market vol_dn): willingness fading. 缩量 chatter beside 下跌 = no-panic grind-lower risk (阴跌); beside 反弹 = a weak, fade-prone rebound. A vol_dn floor with vol-expansion chatter rising is the classic repair signal.', '{"scope": "market", "page_title": "Market Sentiments News (市场情绪新闻)", "source": {"kind": "table", "table": "text.news_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 11}}}'::jsonb, 3),
    ('analysis.text.market-sentiment-news.news_bearish_occurrences', 'text', 'market-sentiment-news', 'news_bearish_occurrences', 'Bearish-tone occurrences', '', 'Occurrences of negative-headline keywords (利空, 看空, 熊市, 做空, … — kw_market bearish): policy/news headwind intensity. Rank spikes cluster at drawdown accelerations — the tone prints AFTER price, so treat it as confirmation, not a trigger; pair with the broadmarket policy themes (kw_theme fiscal/monetary) to see whether the headwind is policy-side.', '{"scope": "market", "page_title": "Market Sentiments News (市场情绪新闻)", "source": {"kind": "table", "table": "text.news_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 14}}}'::jsonb, 4),
    ('analysis.text.market-sentiment-news.news_bullish_occurrences', 'text', 'market-sentiment-news', 'news_bullish_occurrences', 'Bullish-tone occurrences', '', 'Occurrences of positive-headline keywords (利好, 看多, 牛市, 做多, … — kw_market bullish): policy/news tailwind intensity. Sustained >0.75 rank with bearish tone falling = regime support; a bullish burst while price-talk occurrences stay weak = headline hope, not participation — discount it.', '{"scope": "market", "page_title": "Market Sentiments News (市场情绪新闻)", "source": {"kind": "table", "table": "text.news_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 13}}}'::jsonb, 5)
    ) AS v(template_id, tab, page, metric, label, unit, description, spec, ordinal);

    -- ai-market-qa · AI Market Sentiments QA (AI 市场情绪问答) [scope=market]
    --
    -- The SAME keyword audit over the AI Q&A corpus: per day, how many
    -- TIMES each market-description keyword family's keywords OCCUR across
    -- the day's ACTIVE llm_qa questions+answers (llm.llm_qa_keyword_audit
    -- mentions — builds.text extracts with the news audit's vocabulary
    -- and negation rules). The read is the DIVERGENCE against the news
    -- audit (market-sentiment-news): AI tone echoing news tone = the
    -- corpus explaining the tape; AI down-talk spiking while news
    -- down-talk is flat = the AI layer amplifying fear beyond its
    -- sources. (2026-11-01 split of the combined page; corrected from
    -- coverage counts to the keyword audit the same day.)
    INSERT INTO analysis_insight_metrics.insight_templates
    (template_id, tab, page, metric, label, unit, description, spec, ordinal)
    SELECT * FROM (VALUES
    ('analysis.text.ai-market-qa.qa_px_dn_occurrences', 'text', 'ai-market-qa', 'qa_px_dn_occurrences', 'Down-talk occurrences', '', 'Total occurrences of bearish price-talk keywords (下跌, 下降, 回落, 大跌, … — kw_market px_dn) across the day''s ACTIVE AI Q&A questions+answers (llm.llm_qa through the news audit''s own vocabulary and negation rules — 并未下跌 does not count). What the AI corpus SAYS about downside; read against the news-side down-talk occurrences: AI ≈ news = the corpus explaining the tape, AI ≫ news = the AI layer amplifying fear beyond its sources (discount the answers'' tone accordingly).', '{"scope": "market", "page_title": "AI Market Sentiments QA (AI 市场情绪问答)", "source": {"kind": "table", "table": "llm.llm_qa_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 1}}}'::jsonb, 0),
    ('analysis.text.ai-market-qa.qa_px_up_occurrences', 'text', 'ai-market-qa', 'qa_px_up_occurrences', 'Up-talk occurrences', '', 'Occurrences of bullish price-talk keywords (上涨, 上升, 走强, 大涨, … — kw_market px_up) in the day''s AI Q&A questions+answers. AI up-talk spiking while news up-talk stays flat = the answers leaning bullishly beyond the sources; both spiking into stretched-high price = crowded conviction story, sell-strength discipline.', '{"scope": "market", "page_title": "AI Market Sentiments QA (AI 市场情绪问答)", "source": {"kind": "table", "table": "llm.llm_qa_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 0}}}'::jsonb, 1),
    ('analysis.text.ai-market-qa.qa_vol_up_occurrences', 'text', 'ai-market-qa', 'qa_vol_up_occurrences', 'Vol-expansion occurrences', '', 'Occurrences of participation-EXPANSION keywords (放量, 增量资金, 天量, … — kw_market vol_up) in the day''s AI Q&A. The AI answers narrating 放量 alongside direction talk = conviction reading; a QA 放量 burst on quiet price = the corpus front-running engagement that has not printed yet.', '{"scope": "market", "page_title": "AI Market Sentiments QA (AI 市场情绪问答)", "source": {"kind": "table", "table": "llm.llm_qa_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 10}}}'::jsonb, 2),
    ('analysis.text.ai-market-qa.qa_vol_dn_occurrences', 'text', 'ai-market-qa', 'qa_vol_dn_occurrences', 'Vol-contraction occurrences', '', 'Occurrences of participation-CONTRACTION keywords (缩量, 地量, 成交萎缩, … — kw_market vol_dn) in the day''s AI Q&A. QA 缩量 chatter beside 下跌 explanations = the answers reading a no-panic grind (阴跌); beside 反弹 = a weak, fade-prone rebound being flagged by the AI layer itself.', '{"scope": "market", "page_title": "AI Market Sentiments QA (AI 市场情绪问答)", "source": {"kind": "table", "table": "llm.llm_qa_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 11}}}'::jsonb, 3),
    ('analysis.text.ai-market-qa.qa_bearish_occurrences', 'text', 'ai-market-qa', 'qa_bearish_occurrences', 'Bearish-tone occurrences', '', 'Occurrences of negative-headline keywords (利空, 看空, 熊市, 做空, … — kw_market bearish) in the day''s AI Q&A. The answers'' headwind narration; a QA bearish burst while the news bearish tone is flat = the AI layer amplifying negativity — confirmation bias risk in the knowledge base, discount the answers'' framing.', '{"scope": "market", "page_title": "AI Market Sentiments QA (AI 市场情绪问答)", "source": {"kind": "table", "table": "llm.llm_qa_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 14}}}'::jsonb, 4),
    ('analysis.text.ai-market-qa.qa_bullish_occurrences', 'text', 'ai-market-qa', 'qa_bullish_occurrences', 'Bullish-tone occurrences', '', 'Occurrences of positive-headline keywords (利好, 看多, 牛市, 做多, … — kw_market bullish) in the day''s AI Q&A. The answers'' tailwind narration; sustained QA bullish tone with news tone falling = narrative hope outpacing the sources — the classic late-cycle divergence.', '{"scope": "market", "page_title": "AI Market Sentiments QA (AI 市场情绪问答)", "source": {"kind": "table", "table": "llm.llm_qa_keyword_audit", "value": "mentions", "date": "date", "match": {"category_type": 1, "category_code": 13}}}'::jsonb, 5)
    ) AS v(template_id, tab, page, metric, label, unit, description, spec, ordinal);

    -- news-text-states (raw layer) · the Text Sentiment Metrics metrics
    -- [scope=market] — re-keyed from the deleted 'text-metrics' page to
    -- the merged News Text States page (2026-11-22 page merge); the
    -- ck_insight_templates_id_shape contract re-keys the template_ids
    -- with the page (analysis.<tab>.<page>.<metric>).
    --
    -- news-text-states · News Text States (新闻文本状态) [scope=market]
    --
    -- The daily news-mood panel (text.news_text_daily, built by
    -- text.news_text_daily — reshaped 2026-12-12): the mean LLM
    -- sentiment of the digested articles ABOUT the market, per source
    -- class (news_source_class: 1 social media / 2 official / 3 web).
    -- A COINCIDENT reader: the level co-moves with the SAME-day index
    -- return (2026-12-12 study: r 0.72 on reliably-sampled days for the
    -- social class, 0.04 with the next day's) — a mood reading, never a
    -- direction call — and the market link is a SOCIAL link (official
    -- tone does not move with the index). The day's sample is the
    -- reliability key: r 0.02 on 1-3 scored articles, ~0.45 from 8.
    INSERT INTO analysis_insight_metrics.insight_templates
    (template_id, tab, page, metric, label, unit, description, spec, ordinal)
    SELECT * FROM (VALUES
    ('analysis.text.news-text-states.sent_level_social', 'text', 'news-text-states', 'sent_level_social', 'Mood · social media (level)', '[-5,+5]', 'The day''s mean LLM sentiment of the SOCIAL-MEDIA articles about the market (jev-scored [-5,+5]; digested, non-fake, non-blocked origin). A same-day reading of the market: it co-moves with the same day''s index return (r ~0.7 on days with >= 8 scored articles) and shows no relation to the next day''s — use it to read the mood behind today''s tape, never as a forecast. Read it with n_scored: under 8 scored articles the day''s level is noise-dominated.',
     '{"scope": "market", "page_title": "News Text States (新闻文本状态)", "source": {"kind": "table", "table": "text.news_text_daily", "value": "sent_level", "date": "date", "match": {"scope_kind": 0, "source_class": 1}}}'::jsonb, 0),
    ('analysis.text.news-text-states.sent_ema10_social', 'text', 'news-text-states', 'sent_ema10_social', 'Mood · persistent (ema10)', 'σ', 'The persistent social-media mood line: ewm (halflife 10 trading days) of the level''s trailing-60d z. Its own history is narrow (sd ~0.3): read it against ITS OWN quantiles — at/above its p95 = stretched optimistic, at/below p5 = washed-out — as mood context, not a signal (the earlier contrarian-at-the-monthly-tail reading did not reproduce).',
     '{"scope": "market", "page_title": "News Text States (新闻文本状态)", "source": {"kind": "table", "table": "text.news_text_daily", "value": "sent_ema10", "date": "date", "match": {"scope_kind": 0, "source_class": 1}}}'::jsonb, 1),
    ('analysis.text.news-text-states.sent_z_social', 'text', 'news-text-states', 'sent_z_social', 'Mood · day shock (z)', 'σ', 'The day''s social-media mood as a deviation from its trailing 60-trading-day mean, in std units (the day inside its own window; min 10 obs). A large same-day z with a large same-day index move is the mood echoing the tape (about a quarter of the mood''s variance is that echo) — state, not a lead.',
     '{"scope": "market", "page_title": "News Text States (新闻文本状态)", "source": {"kind": "table", "table": "text.news_text_daily", "value": "sent_z", "date": "date", "match": {"scope_kind": 0, "source_class": 1}}}'::jsonb, 2),
    ('analysis.text.news-text-states.level_official', 'text', 'news-text-states', 'level_official', 'Official tone (level)', '[-5,+5]', 'The day''s mean LLM sentiment of the OFFICIAL (prc_gov) articles about the market. Official tone does NOT move with the index day to day (same-day r ~0.00): read it as policy stance / official framing — a persistently high official tone against a falling social mood is a framing gap, not a market-timing input. Thin most days (~5 scored articles) — check the sample.',
     '{"scope": "market", "page_title": "News Text States (新闻文本状态)", "source": {"kind": "table", "table": "text.news_text_daily", "value": "sent_level", "date": "date", "match": {"scope_kind": 0, "source_class": 2}}}'::jsonb, 3),
    ('analysis.text.news-text-states.kw_tone_z', 'text', 'news-text-states', 'kw_tone_z', 'Keyword tone (z)', 'σ', 'An of-the-words cross-check on the LLM read: up-family minus down-family kw_market mentions (上涨 / 大涨 / 反弹 vs 下跌 / 大跌 / 回调 / 跌破), non-trading days rolled forward, sign·log1p compressed, trailing-60d z. It co-moves with the same-day return (~0.5) and carries no forward relation; agreement with the mood z corroborates the day''s reading, disagreement flags an ambiguous news day — discount both.',
     '{"scope": "market", "page_title": "News Text States (新闻文本状态)", "source": {"kind": "table", "table": "text.news_text_daily", "value": "kw_tone_z", "date": "date", "match": {"scope_kind": 0, "source_class": 0}}}'::jsonb, 4)
    ) AS v(template_id, tab, page, metric, label, unit, description, spec, ordinal);

    -- trending-topics · Trending Topics (热门话题) [scope=market]
    --
    -- The day LEDGER of the keyword-presence panel (text.news_topic_days,
    -- built by text.news_topics, 2026-12-13): per trading day, the
    -- corpus's attention volume against its own trailing baseline. The
    -- per-TOPIC readings (the presence increment z, its rung, the
    -- increment beside the underlying's same-day move) are keyed by
    -- topic and resolved through the page's own endpoints — the registry
    -- carries the topic-agnostic day figures. Verified on the built
    -- table 2026-12-13 (the DDL banners of database/sql/text/
    -- news_topic_*.sql hold the figures).
    INSERT INTO analysis_insight_metrics.insight_templates
    (template_id, tab, page, metric, label, unit, description, spec, ordinal)
    SELECT * FROM (VALUES
    ('analysis.text.trending-topics.day_attention_z', 'text', 'trending-topics', 'day_attention_z', 'Attention · day (z)', 'σ', 'The day''s digested-article count as a deviation from its trailing 60-trading-day mean, in sqrt-count standard deviations (the day excluded, at least 20 covered days, sd floor 0.35). The attention increment tracks the SIZE of the same-day SSE Composite move (r 0.33 with the absolute return; the 31 days at z ≥ 3 averaged a 2.6% absolute move and reached 2% on 74% of them, against 0.6% and 15% on the z < 1 days) and nothing of the next day''s (r 0.08): a same-day reading of how much of the tape was talked about — size the attention around a big move with it, never forecast from it.',
     '{"scope": "market", "page_title": "Trending Topics (热门话题)", "source": {"kind": "table", "table": "text.news_topic_days", "value": "z", "date": "date"}}'::jsonb, 0),
    ('analysis.text.trending-topics.day_articles', 'text', 'trending-topics', 'day_articles', 'Attention · articles', '', 'Digested, non-fake, non-blocked articles of the trading day (article dates rolled forward to the SSE calendar). A ZERO is an uncovered day — no digested articles arrived, not a quiet day: read no topic off it. The day''s volume is the denominator of every topic''s share and the baseline of its increment: check it before reading a topic count (a count looks large on a thin day only against its own topic baseline).',
     '{"scope": "market", "page_title": "Trending Topics (热门话题)", "source": {"kind": "table", "table": "text.news_topic_days", "value": "n_articles", "date": "date"}}'::jsonb, 1),
    ('analysis.text.trending-topics.day_topics', 'text', 'trending-topics', 'day_topics', 'Attention · topics talked', '', 'Distinct topics (categories of the seeded keyword vocabulary — 129 industries, 20 market states, 13 themes) with at least one article on the day: the breadth of the attention. A day whose talk concentrates on few topics is a themed day — read the leading topics'' increments beside their underlyings'' same-day moves; a broad count with no topic at a rung is chatter.',
     '{"scope": "market", "page_title": "Trending Topics (热门话题)", "source": {"kind": "table", "table": "text.news_topic_days", "value": "n_topics", "date": "date"}}'::jsonb, 2)
    ) AS v(template_id, tab, page, metric, label, unit, description, spec, ordinal);


-- ============================================================================
--  Page docs (insight_page_docs) — the tab's page-level ask descriptions
--  and biz keywords. Same per-tab DELETE+INSERT re-sync contract as the
--  metrics above.
-- ============================================================================

DELETE FROM analysis_insight_metrics.insight_page_docs WHERE tab = 'text';

INSERT INTO analysis_insight_metrics.insight_page_docs (tab, page, title, doc, keywords) VALUES
    ('text', 'ai-market-qa', 'AI Market Sentiments QA (AI 市场情绪问答)',
     'The AI half of the sentiments pair: the LLM Q&A knowledge base (llm.llm_qa — one ask-and-answer per industry per day, written by llm_agents), audited through the SAME seeded keyword vocabulary as the news side (static.keyword_maps over llm.llm_qa_keywords — negation-aware: 并未下跌 never counts). Each metric counts, per day, how many TIMES a market-description keyword family OCCURS across the day''s questions+answers — 下跌… vs 上涨…, 放量… vs 缩量…, 利空… vs 利好… (every hit counts, 大涨 twice = 2) — each with its 10y rarity rank. The read is the DIVERGENCE against the news audit (market-sentiment-news): AI tone echoing news tone = the corpus explaining the tape; AI tone spiking while news tone is flat = the AI layer amplifying beyond its sources — discount that framing.',
     ARRAY['AI 问答', 'llm_qa', 'keyword audit', '下跌', '上涨', '放量', '缩量', '利好', '利空', 'AI market sentiment', 'tone divergence', 'llm.llm_qa_keyword_audit']),
    ('text', 'market-sentiment-news', 'Market Sentiments News (市场情绪新闻)',
     'The news half of the sentiments pair: what the news corpus (text.news — zhihu market recaps, gov.cn policy, PBoC operations) is SAYING, audited through the seeded keyword vocabulary (static.keyword_maps) rather than price numerics. Each metric counts, per day, how many TIMES each market-description keyword family''s keywords OCCUR — 下跌… vs 上涨…, 放量… vs 缩量…, 利空… vs 利好… (every hit counts, 大涨 twice in one article = 2; negated hits never count) — each with its 10y rarity rank. Read the pairs, not single gauges: 放量+上涨 = conviction, 缩量+下跌 = grind risk; tone prints after price, so the audit is a confirmation/positioning layer — the feed on the page shows the actual articles behind any spike.',
     ARRAY['news sentiment', 'keyword audit', '下跌', '上涨', '放量', '缩量', '利好', '利空', 'market mood', 'fear greed', 'capitulation', 'participation', 'occurrences', 'text.news_keyword_audit']),
    ('text', 'news-text-states', 'News Text States (新闻文本状态)',
     'The daily news-mood panel (text.news_text_daily, built by text.news_text_daily; consolidated 2026-12-12): the mean LLM sentiment of the digested articles ABOUT the market, per source class — social media / all / official / web — never blended, because the market link lives in the social class (same-day r ~0.7 on reliably-sampled days) while official tone does not move with the index. TWO semantic charts over one shared time window: the mood against the index (the same-day mapping) and the persistent / shock mood lines read against their own quantiles (the source-classes / keyword-tone / mapping-quality charts were demised 2026-12-12; the mapping lives in the page''s chips — the same-day / next-day ρ over the reliably-sampled days). A COINCIDENT reader — the mood tracks the same day''s return and shows no relation to the next day''s: assistant info on the mood behind the tape, never a forecast (the earlier contrarian / abnormal-coverage / industry-event readings did not reproduce and were retired).',
     ARRAY['news text state', 'news mood', 'market sentiment', '文本情绪', '情绪状态', '情绪指标', 'social media sentiment', '社交媒体情绪', 'official media tone', '官媒基调', 'keyword tone', 'same-day', 'text.news_text_daily', 'news_text_daily']),
    ('text', 'trending-topics', 'Trending Topics (热门话题)',
     'The keyword-presence panel (text.news_topic_presence, built by text.news_topics; 2026-12-13): per topic — an industry, a market state or a theme of the seeded keyword vocabulary (static.keyword_maps) — how many digested articles mention its keywords against the topic''s own trailing 60-trading-day baseline (the presence increment, a sqrt-count z rung''d elevated ≥ 1.5 / burst ≥ 2 / strong ≥ 3), each set beside its underlying''s SAME-DAY move (the industry composite; the mean of the industry''s mapped indices / ETFs where no composite exists; the SSE Composite for market-state and theme topics). Measured on the built table: the increment tracks the SIZE of the same-day move (industry topics: a burst day averages a 2.25% absolute move against 1.20% on the other days and reaches 2% on 34% of days against 14%; corr 0.13), barely its sign, and nothing of the next day''s — the news follows the tape. The talk direction (the sharp up / down price words) leans with the day''s sign on burst days (tone–return corr 0.32). A COINCIDENT reader — what the market was talking about as it moved: assistant info, never a forecast.',
     ARRAY['trending topics', '热门话题', '话题热度', 'keyword presence', 'news attention', '关注度', 'presence increment', '话题增量', 'text.news_topic_presence', 'text.news_topic_days', 'news_topics', 'keyword maps', 'static.keyword_maps', 'same-day', 'burst']);

