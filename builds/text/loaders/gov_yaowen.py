"""builds.text.loaders.gov_yaowen — gov.cn 要闻: the State Council's top news
(incl. 国务院常务会议).

Every crawled ``articles/*.md`` PLUS titles-only rows from
``gov_yaowen_titles.csv`` — the list's tv.cctv.com video links carry no
content page and stay title-only. The merge lives on
:class:`builds.text.loaders.gov_list.GovListLoader`.
"""
from __future__ import annotations

from typing import Any, Dict, List

from builds.text import paths
from builds.text.loaders.gov_list import GovListLoader, GovListSource

SOURCE = "gov_yaowen"

_SPEC = GovListSource(
    source=SOURCE,
    articles_dir=paths.GOV_YAOWEN_ARTICLES_DIR,
    titles_csv=paths.GOV_YAOWEN_TITLES_CSV,
)
_LOADER = GovListLoader(_SPEC)


def load_gov_yaowen() -> List[Dict[str, Any]]:
    """gov.cn 要闻: every crawled article .md PLUS the titles never crawled
    (content=None)."""
    return _LOADER.load()
