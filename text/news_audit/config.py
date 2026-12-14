"""Config for text.news_audit — the news audits (providers, content,
daily coverage).

Four tables in the text schema (DDL: database/sql/text/):
  text.news_providers        — origin registry (source, author), the
                               news_type / provider_type classifications,
                               is_blocked
  text.news_provider_audit   — per 5d window per origin
  text.news_content_audit    — per 5d window per industry (+ keyword rollup)
  text.news_coverage_audit   — per TRADING DAY per industry ('000001' =
                               the whole-market rollup row): article /
                               digested / fake counts, the daily grain
                               the text panel reads as its flow basis
                               (the 2026-11-22 coverage migration)
"""
from __future__ import annotations

from datetime import date

ANALYSIS_NAME = "news_audit"
DESCRIPTION = (
    "News audit: syncs the text.news_providers origin registry (source, "
    "author, news_type, is_blocked — auto-blocked once its audit history "
    "carries more than one fake item) and builds the audit tables — "
    "text.news_provider_audit (per 5d window per origin: items, digested, "
    "fake share, avg sentiment, avg word count, industry spread), "
    "text.news_content_audit (per 5d window per industry: the same "
    "metrics plus the keyword rollup) and text.news_coverage_audit (per "
    "trading day per industry: article / digested / fake counts at the "
    "daily grain, '000001' = the whole-market rollup — the article-day "
    "probe text.news_text_daily's incremental run reads)."
)

# --- Window grid ------------------------------------------------------------

#: Window length AND stride in CALENDAR days (non-overlapping tiling).
WINDOW_DAYS = 5

#: Fixed epoch anchor for the window grid (a Monday). Window starts are
#: ANCHOR_DATE + 5k calendar days; the fixed epoch keeps the tiling stable
#: across runs (any date belongs to exactly one window, forever).
ANCHOR_DATE = date(2000, 1, 3)

#: Days of slack during which an already-complete window still recomputes —
#: late LLM digestions (fail-soft after the article) and late keyword
#: rewrites must be able to correct a just-closed window's verdicts.
GRACE_DAYS = 15

# --- Tables ------------------------------------------------------------------

PROVIDERS_TABLE = "text.news_providers"
PROVIDER_AUDIT_TABLE = "text.news_provider_audit"
CONTENT_AUDIT_TABLE = "text.news_content_audit"
COVERAGE_TABLE = "text.news_coverage_audit"

#: The coverage audit's whole-market rollup industry_id (the SSE
#: Composite code — matches text.news_text_daily's market scope_code).
MARKET_ROLLUP = "000001"

# --- Coverage toggle ----------------------------------------------------------
#
# --coverage {all|providers|content|coverage}: which audits the run
# executes (default all). 'providers'/'content' are the 5-day window
# audits; 'coverage' is the daily per-industry coverage grain
# (text.news_coverage_audit) the text panel reads. The registry sync
# always runs (cheap, and the window grids' date span comes from it).

COVERAGE_CHOICES = ("all", "providers", "content", "coverage")

# Days since the unix epoch of the anchor date — the grid's integer origin.
ANCHOR_DAYS = (ANCHOR_DATE - date(1970, 1, 1)).days

# --- Origin classification ---------------------------------------------------
#
# The origin rule tables (SOURCE_NEWS_TYPE / SOURCE_PROVIDER_TYPE / the
# substring guards) and the classify engine MOVED to
# text/news_classify (2026-11-29) — one rule home shared with
# builds.text's recap tagging and the fake-news detector's category
# hints. The registry sync (steps.ProviderRegistryStep) classifies
# through text.news_classify.NewsOriginClassifier.standard(): the same
# exact/substring/default shape — an unmapped source is a scraped web
# portal (provider_type 3) / a news article (news_type 0), never the
# 99-other fallback — plus the official-media substring guard the old
# table lacked (news.cctv.cn & co now land prc_gov).
