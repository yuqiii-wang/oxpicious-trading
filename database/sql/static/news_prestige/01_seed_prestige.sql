-- ============================================================================
--  static.news_prestige seed — provider-level prestige rows + exact-origin
--  (provider, author) overrides.
--
--  One row per curated PROVIDER (author = '' — the provider-level grain)
--  plus curated (provider, author) overrides for official pipelines whose
--  authors span central wire outlets (新华社 / 中国政府网 / 经济日报 / 人民日报)
--  down to non-market ministries (教育部网站). Covers the downloader
--  pipelines (gov / gov_yaowen / gov_policy / ndrc / pboc_oma / pboc_omo /
--  pboc_lpr / zhihu / ai_daily) and the recurring web/finance-media outlets
--  in text.news; everything else (the long-tail one-article sites) stays
--  unranked and orders after these by count.
--
--  Recalibrated 2026-12-08 against the 2024–2026 empirical importance audit:
--    • added gov_yaowen (rank 2, Xinhua Politburo/State Council wire) and
--      gov_policy (rank 3, 87.8% rank 1+2) — previously unranked (NULLS LAST)
--      so official Politburo communiqués sank below zhihu posts;
--    • added (provider, author) overrides inside gov / gov_yaowen / gov_policy;
--    • added flagship finance media (财联社 / 财新网 / 澎湃新闻 / 21财经 /
--      每日经济新闻 / 界面新闻 / 中证网 / 同花顺 / 证券时报);
--    • demoted zhihu from rank 10 → 28 (below finance media & portals, matching
--      its 4.51% fake rate, 0.9% rank-2 and 17.4% stimulus rate).
--
--  rank — display order, lower first (official sources lead, finance media
--         next, portals, social media, catch-all `web` last); tier —
--         text.news_providers news_type vocabulary + `aggregator`; label —
--         the chip tooltip.
--  THIS FILE is the prestige vocabulary's source of record: re-applies
--  by DELETE of everything + INSERT (run whole file in ONE transaction).
--  Never hand-UPDATE a row; edit here and re-apply.
-- ============================================================================

BEGIN;
DELETE FROM static.news_prestige;

-- 1-8  official / pipeline sources
INSERT INTO static.news_prestige (provider, author, prestige) VALUES
('gov',        '', '{"rank": 1, "tier": "news_article",     "label": "政府官网"}'),
('gov_yaowen', '', '{"rank": 2, "tier": "news_article",     "label": "国务院要闻"}'),
('gov_policy', '', '{"rank": 3, "tier": "news_article",     "label": "最新政策"}'),
('ndrc',       '', '{"rank": 4, "tier": "news_article",     "label": "发改委"}'),
('pboc_oma',   '', '{"rank": 5, "tier": "financial_report", "label": "央行公告"}'),
('pboc_omo',   '', '{"rank": 6, "tier": "financial_report", "label": "央行OMO"}'),
('pboc_lpr',   '', '{"rank": 7, "tier": "financial_report", "label": "央行LPR"}'),
('ai_daily',   '', '{"rank": 8, "tier": "ai_digest",        "label": "AI日报"}');

-- Exact (provider, author) overrides for official pipelines: central wire &
-- flagship economic outlets lead; non-market ministries demote below finance media.
INSERT INTO static.news_prestige (provider, author, prestige) VALUES
('gov',        '新华社',          '{"rank": 1,  "tier": "news_article", "label": "新华社"}'),
('gov',        '中国政府网',      '{"rank": 1,  "tier": "news_article", "label": "中国政府网"}'),
('gov',        '经济日报',        '{"rank": 2,  "tier": "news_article", "label": "经济日报"}'),
('gov',        '人民日报',        '{"rank": 2,  "tier": "news_article", "label": "人民日报"}'),
('gov',        '经济参考报',      '{"rank": 2,  "tier": "news_article", "label": "经济参考报"}'),
('gov',        '中国人民银行网站', '{"rank": 3,  "tier": "news_article", "label": "央行网站"}'),
('gov',        '财政部网站',      '{"rank": 3,  "tier": "news_article", "label": "财政部网站"}'),
('gov',        '国家发展改革委网站', '{"rank": 3, "tier": "news_article", "label": "发改委网站"}'),
('gov',        '国家统计局网站',  '{"rank": 3,  "tier": "news_article", "label": "统计局网站"}'),
('gov',        '教育部网站',      '{"rank": 45, "tier": "news_article", "label": "教育部网站"}'),
('gov_yaowen', '新华社',          '{"rank": 1,  "tier": "news_article", "label": "新华社要闻"}'),
('gov_yaowen', '人民日报',        '{"rank": 2,  "tier": "news_article", "label": "人民日报要闻"}'),
('gov_policy', '新华社',          '{"rank": 1,  "tier": "news_article", "label": "新华社政策"}');

-- 9  central state media appearing as standalone web sources
INSERT INTO static.news_prestige (provider, author, prestige) VALUES
('新华社',      '', '{"rank": 9,  "tier": "news_article", "label": "新华社"}'),
('新华网',      '', '{"rank": 9,  "tier": "news_article", "label": "新华网"}'),
('人民日报',    '', '{"rank": 9,  "tier": "news_article", "label": "人民日报"}'),
('人民网',      '', '{"rank": 9,  "tier": "news_article", "label": "人民网"}'),
('中国政府网',  '', '{"rank": 9,  "tier": "news_article", "label": "中国政府网"}'),
('中国新闻网',  '', '{"rank": 9,  "tier": "news_article", "label": "中国新闻网"}'),
('中国经济网',  '', '{"rank": 9,  "tier": "news_article", "label": "中国经济网"}');

-- 10-19  finance media (above general portals & social UGC)
INSERT INTO static.news_prestige (provider, author, prestige) VALUES
('财联社',      '', '{"rank": 10, "tier": "news_article", "label": "财联社"}'),
('财新网',      '', '{"rank": 11, "tier": "news_article", "label": "财新网"}'),
('证券时报网',  '', '{"rank": 12, "tier": "news_article", "label": "证券时报"}'),
('证券时报',    '', '{"rank": 12, "tier": "news_article", "label": "证券时报"}'),
('第一财经',    '', '{"rank": 13, "tier": "news_article", "label": "第一财经"}'),
('澎湃新闻',    '', '{"rank": 13, "tier": "news_article", "label": "澎湃新闻"}'),
('21财经',      '', '{"rank": 14, "tier": "news_article", "label": "21世纪经济报道"}'),
('新浪财经',    '', '{"rank": 14, "tier": "news_article", "label": "新浪财经"}'),
('每日经济新闻', '', '{"rank": 15, "tier": "news_article", "label": "每日经济新闻"}'),
('东方财富网',  '', '{"rank": 15, "tier": "news_article", "label": "东方财富"}'),
('同花顺财经',  '', '{"rank": 16, "tier": "news_article", "label": "同花顺"}'),
('同花顺',      '', '{"rank": 16, "tier": "news_article", "label": "同花顺"}'),
('界面新闻',    '', '{"rank": 17, "tier": "news_article", "label": "界面新闻"}'),
('基金报官网',  '', '{"rank": 17, "tier": "news_article", "label": "中国基金报"}'),
('中证网',      '', '{"rank": 17, "tier": "news_article", "label": "中证网"}'),
('证券之星',    '', '{"rank": 18, "tier": "news_article", "label": "证券之星"}'),
('南方财富网',  '', '{"rank": 19, "tier": "news_article", "label": "南方财富网"}');

-- 20-27  general news portals
INSERT INTO static.news_prestige (provider, author, prestige) VALUES
('腾讯新闻',    '', '{"rank": 20, "tier": "news_article", "label": "腾讯新闻"}'),
('网易',        '', '{"rank": 21, "tier": "news_article", "label": "网易"}'),
('网易新闻',    '', '{"rank": 22, "tier": "news_article", "label": "网易新闻"}'),
('新浪新闻',    '', '{"rank": 23, "tier": "news_article", "label": "新浪新闻"}'),
('新浪网',      '', '{"rank": 24, "tier": "news_article", "label": "新浪网"}'),
('搜狐',        '', '{"rank": 25, "tier": "news_article", "label": "搜狐"}'),
('搜狐网',      '', '{"rank": 26, "tier": "news_article", "label": "搜狐网"}'),
('搜狐新闻',    '', '{"rank": 27, "tier": "news_article", "label": "搜狐新闻"}'),
('今日头条',    '', '{"rank": 27, "tier": "news_article", "label": "今日头条"}');

-- 28-35  social / community platforms (zhihu demoted from 10 → 28)
INSERT INTO static.news_prestige (provider, author, prestige) VALUES
('zhihu',       '', '{"rank": 28, "tier": "social_media", "label": "知乎"}'),
('知乎',        '', '{"rank": 29, "tier": "social_media", "label": "知乎"}'),
('雪球',        '', '{"rank": 30, "tier": "social_media", "label": "雪球"}'),
('财富号',      '', '{"rank": 31, "tier": "social_media", "label": "财富号"}'),
('韭研公社',    '', '{"rank": 32, "tier": "social_media", "label": "韭研公社"}'),
('知乎专栏',    '', '{"rank": 33, "tier": "social_media", "label": "知乎专栏"}'),
('微信公众平台', '', '{"rank": 34, "tier": "social_media", "label": "微信公众号"}');

-- 40+  aggregators / catch-all
INSERT INTO static.news_prestige (provider, author, prestige) VALUES
('163.com',     '', '{"rank": 40, "tier": "aggregator",   "label": "163.com"}'),
('web',         '', '{"rank": 90, "tier": "aggregator",   "label": "网络来源"}');
COMMIT;
