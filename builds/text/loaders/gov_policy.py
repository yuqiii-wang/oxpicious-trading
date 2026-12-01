"""builds.text.loaders.gov_policy — gov.cn 最新政策: the policy DOCUMENTS
(国务院 / 部门文件).

Every crawled ``articles/*.md`` PLUS titles-only rows from
``gov_policy_titles.csv`` for documents the crawl has not reached yet
(content=None). The merge lives on
:class:`builds.text.loaders.gov_list.GovListLoader`.
"""
from __future__ import annotations

from typing import Any, Dict, List

from builds.text import paths
from builds.text.loaders.gov_list import GovListLoader, GovListSource

SOURCE = "gov_policy"

_SPEC = GovListSource(
    source=SOURCE,
    articles_dir=paths.GOV_POLICY_ARTICLES_DIR,
    titles_csv=paths.GOV_POLICY_TITLES_CSV,
)
_LOADER = GovListLoader(_SPEC)


def load_gov_policy() -> List[Dict[str, Any]]:
    """gov.cn 最新政策: every crawled document .md PLUS the titles the crawl
    has not reached yet (content=None)."""
    return _LOADER.load()
