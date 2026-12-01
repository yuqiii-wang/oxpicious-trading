"""builds.text.paths — Source directories for the downloaded news text.

The downloaders (downloads.macro.*) write under ``temps/``; this module pins
the exact directories once so loaders.py and __main__.py share one source of
truth (same pattern as builds._commons.paths).
"""
from __future__ import annotations

import os

from _common.build_commons import PROJECT_ROOT

# gov.cn 政策解读 — title list + articles_index.csv + articles/*.md
GOV_NEWS_DIR = os.path.join(PROJECT_ROOT, "temps", "gov_news")
GOV_ARTICLES_DIR = os.path.join(GOV_NEWS_DIR, "articles")
GOV_TITLES_CSV = os.path.join(GOV_NEWS_DIR, "gov_news_titles.csv")
GOV_ARTICLES_INDEX_CSV = os.path.join(GOV_NEWS_DIR, "articles_index.csv")

# gov.cn 最新政策 — the policy DOCUMENTS (same layout as 政策解读)
GOV_POLICY_DIR = os.path.join(PROJECT_ROOT, "temps", "gov_policy")
GOV_POLICY_ARTICLES_DIR = os.path.join(GOV_POLICY_DIR, "articles")
GOV_POLICY_TITLES_CSV = os.path.join(GOV_POLICY_DIR, "gov_policy_titles.csv")

# gov.cn 要闻 — the State Council's top news (same layout)
GOV_YAOWEN_DIR = os.path.join(PROJECT_ROOT, "temps", "gov_yaowen")
GOV_YAOWEN_ARTICLES_DIR = os.path.join(GOV_YAOWEN_DIR, "articles")
GOV_YAOWEN_TITLES_CSV = os.path.join(GOV_YAOWEN_DIR, "gov_yaowen_titles.csv")

# ndrc.gov.cn 新闻发布 — title list + articles/*.md (the detail crawl,
# 2026-11-30 — before it this source was titles-only)
NDRC_NEWS_DIR = os.path.join(PROJECT_ROOT, "temps", "ndrc_news")
NDRC_ARTICLES_DIR = os.path.join(NDRC_NEWS_DIR, "articles")
NDRC_TITLES_CSV = os.path.join(NDRC_NEWS_DIR, "ndrc_news_titles.csv")

# pboc.gov.cn — per-article .md (frontmatter + fenced raw body)
PBOC_LPR_NEWS_DIR = os.path.join(PROJECT_ROOT, "temps", "pboc_lpr_news")
PBOC_OMO_NEWS_DIR = os.path.join(PROJECT_ROOT, "temps", "pboc_repo_news")
PBOC_OMA_NEWS_DIR = os.path.join(PROJECT_ROOT, "temps", "pboc_oma_news")

# zhihu — one JSON per (keyword, target_date), items inside
ZHIHU_NEWS_DIR = os.path.join(PROJECT_ROOT, "temps", "zhihu_news")

# ai daily — one JSON per target biz date (answer + search references +
# embedded movers envelope) plus the per-plan *_movers.json envelopes
AI_DAILY_DIR = os.path.join(PROJECT_ROOT, "temps", "ai_daily")

# Canonical SEC classification catalog — read via
# database.sec_statics.classification_store.load_catalog() from the
# database/sec_statics/sec_classification/ shard tree (no path constant
# needed here any more). The news keyword taxonomy lives in the DB now:
# static.keyword_maps (database/sql/static/keyword_maps/ seed files, read
# via _common.keyword_maps) — the former downloads/macro/gov/keywords.json
# was its bootstrap source only.
