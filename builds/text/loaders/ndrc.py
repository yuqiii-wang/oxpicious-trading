"""builds.text.loaders.ndrc — ndrc.gov.cn 新闻发布 articles + title list.

Every crawled ``articles/*.md`` (pseudo-YAML frontmatter + ``## Body``
markdown, content images as ``<img>`` tags) PLUS titles-only rows from
``ndrc_news_titles.csv`` for titles never crawled (content=None). The
merge lives on :class:`builds.text.loaders.gov_list.GovListLoader` (shared
with the other gov-family lists — see its docstring); before the detail
crawl existed (2026-11-30) this source loaded titles only.
"""
from __future__ import annotations

from typing import Any, Dict, List

from builds.text import paths
from builds.text.loaders.gov_list import GovListLoader, GovListSource

SOURCE = "ndrc"

_SPEC = GovListSource(
    source=SOURCE,
    articles_dir=paths.NDRC_ARTICLES_DIR,
    titles_csv=paths.NDRC_TITLES_CSV,
)
_LOADER = GovListLoader(_SPEC)


def load_ndrc_news() -> List[Dict[str, Any]]:
    """ndrc.gov.cn 新闻发布: every crawled article .md (frontmatter + ## Body)
    PLUS every title from the titles CSV that was never crawled
    (content=None)."""
    return _LOADER.load()
