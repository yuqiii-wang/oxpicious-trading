"""builds.text.loaders.gov_list — one gov.cn title list as news rows.

Every gov.cn list (政策解读, 最新政策, 要闻) lands the same way under
``temps/<list>/``: a titles CSV written by the downloader plus a cache of
per-article ``articles/*.md`` files (pseudo-YAML frontmatter + ``## Body``
markdown) for the detail pages it crawled. :class:`GovListLoader` merges the
two for ONE list; the per-list identity (the text.news source name + the
downloader's output paths) is a :class:`GovListSource`, so a new list is a
new spec, not a new loader. Rows carry the loader shape documented in
:mod:`builds.text.loaders`.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List

from pydantic import BaseModel

from builds.text.loaders._parsing import (
    load_md_articles, parse_date_str, read_csv_rows,
)

logger = logging.getLogger(__name__)


class GovListSource(BaseModel):
    """One gov.cn list's identity: its text.news source name and the
    downloader's output paths under ``temps/``."""

    source: str
    articles_dir: str
    titles_csv: str


class GovListLoader:
    """Loads one gov.cn list: every crawled ``articles/*.md`` (frontmatter +
    ``## Body``) PLUS every title from the titles CSV that was never crawled
    (content=None).

    ``articles_index.csv`` is the downloader's crawl STATE file (it only
    reflects the latest run), so the ``.md`` files — one per crawled
    article, self-describing via frontmatter — are the source of truth for
    content; the titles CSV guarantees full title coverage. A title whose
    detail page is still queued in a backfill is loaded title-only now and
    picks its body up on the build after the crawl reaches it (the upsert
    keys on title + source + date).
    """

    def __init__(self, spec: GovListSource) -> None:
        self.spec = spec

    def load(self) -> List[Dict[str, Any]]:
        # Articles first: frontmatter carries title/pub_date/url + the body.
        articles = load_md_articles(
            self.spec.articles_dir, "*.md", self.spec.source,
            body_header="## Body", fenced=False,
        )
        crawled_urls = {a["url"] for a in articles if a["url"]}

        rows: List[Dict[str, Any]] = list(articles)
        n_dup = 0
        for r in read_csv_rows(self.spec.titles_csv):
            title = (r.get("title") or "").strip()
            pub_date = parse_date_str(r.get("pub_date"))
            if not title or pub_date is None:
                continue
            url = (r.get("url") or "").strip() or None
            if url in crawled_urls:
                n_dup += 1  # already loaded from its .md (with content)
                continue
            rows.append({
                "title": title,
                "content": None,
                "date": pub_date,
                "source": self.spec.source,
                "url": url,
                "author": None,  # titles CSV carries no 来源 — the .md rows do
            })
        if n_dup:
            logger.info("    [%s] %d crawled titles merged with their .md bodies",
                        self.spec.source, n_dup)
        return rows
