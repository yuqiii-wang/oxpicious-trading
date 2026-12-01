"""builds.text.loaders.gov — gov.cn 政策解读 articles + title list.

Every crawled ``articles/*.md`` (pseudo-YAML frontmatter + ``## Body``
markdown) PLUS titles-only rows from ``gov_news_titles.csv`` for titles
never crawled (content=None). The merge lives on
:class:`builds.text.loaders.gov_list.GovListLoader` (shared with the other
gov.cn lists — see its docstring for why the two files merge).
"""
from __future__ import annotations

from typing import Any, Dict, List

from builds.text import paths
from builds.text.loaders.gov_list import GovListLoader, GovListSource

SOURCE = "gov"

_SPEC = GovListSource(
    source=SOURCE,
    articles_dir=paths.GOV_ARTICLES_DIR,
    titles_csv=paths.GOV_TITLES_CSV,
)
_LOADER = GovListLoader(_SPEC)


def load_gov_news() -> List[Dict[str, Any]]:
    """gov.cn 政策解读: every crawled article .md (frontmatter + ## Body)
    PLUS every title from the titles CSV that was never crawled
    (content=None)."""
    return _LOADER.load()
