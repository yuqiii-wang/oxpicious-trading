"""ArticleWritePlan — data definition.

What ONE builds.text run writes for the in-scope articles, decided from the
stored text.news state before the upsert
(:func:`builds.text.upsert.plan_article_writes`)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List


@dataclass(frozen=True)
class ArticleWritePlan:
    """The parsed article rows of one run, split by the work they need.

    The same row dicts ride several lists (a new article is upserted,
    re-keyworded and indexed); ``unchanged`` counts the rows that need
    nothing and are skipped entirely.
    """

    upsert_rows: List[Dict[str, Any]]    # new, or a compared stored column changed
    keyword_rows: List[Dict[str, Any]]   # new, or word_count / industry_id changed
    index_rows: List[Dict[str, Any]]     # new or stored without a search_tsv — index if missing
    reindex_rows: List[Dict[str, Any]]   # stored rows whose content changed — re-index unconditionally
    unchanged: int                       # in-scope rows needing nothing
