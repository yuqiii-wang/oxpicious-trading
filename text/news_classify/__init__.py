"""text.news_classify — the news origin / item classification rules.

ONE rule home for the classification the repo derives from a news
item's source and shape (moved out of text/news_audit/config.py
2026-11-29; builds.text and the fake-news detector re-use it instead of
re-deriving source semantics):

  * origin types — text.news_providers.news_type / provider_type,
    written by the registry sync (text.news_audit
    ProviderRegistryStep) via :class:`NewsOriginClassifier`
  * item scope — the label_dim 'news_scope_kind' code via
    :class:`NewsScopeClassifier` (owns the broad-market recap title
    rule builds.text tags BROAD_SSE with)
  * category hints — the deterministic news_category fallback the
    fake-news detector uses when its jev argmax gates out, via
    :class:`NewsCategoryHintClassifier`

Rule tables live in ``config``; the engines in ``classifier``.
"""
from text.news_classify.classifier import (
    BROAD_MARKET_RECAP_INDUSTRY_ID,
    ExactSourceRule,
    DefaultSourceRule,
    NewsCategoryHintClassifier,
    NewsOriginClassification,
    NewsOriginClassifier,
    NewsScopeClassifier,
    OriginTypeRule,
    SubstringSourceRule,
    is_general_broad_recap_title,
)
from text.news_classify.config import (
    OFFICIAL_MEDIA_SOURCE_SUBSTRINGS,
    SOURCE_NEWS_TYPE,
    SOURCE_PROVIDER_TYPE,
    SOCIAL_MEDIA_SOURCE_SUBSTRINGS,
)

__all__ = [
    "BROAD_MARKET_RECAP_INDUSTRY_ID",
    "DefaultSourceRule",
    "ExactSourceRule",
    "NewsCategoryHintClassifier",
    "NewsOriginClassification",
    "NewsOriginClassifier",
    "NewsScopeClassifier",
    "OFFICIAL_MEDIA_SOURCE_SUBSTRINGS",
    "OriginTypeRule",
    "SOURCE_NEWS_TYPE",
    "SOURCE_PROVIDER_TYPE",
    "SOCIAL_MEDIA_SOURCE_SUBSTRINGS",
    "SubstringSourceRule",
    "is_general_broad_recap_title",
]
