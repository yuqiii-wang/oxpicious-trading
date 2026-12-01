"""Crawl gov.cn 政策解读 article detail pages (every title since the crawl floor).

Reads the title list produced by :mod:`downloads.macro.gov.news`
(``temps/gov_news/gov_news_titles.csv``), loads the seeded keyword map
(``static.keyword_maps`` via ``_common.keyword_maps`` — industry + broadmarket
rows only: market descriptions are text-audit vocabulary, not crawl topics),
builds a reverse map (keyword -> [(type, category), ...]) at runtime, scans
each title for keyword mentions (the categories ride the ``.md`` front-matter
as metadata; the crawl itself is UNGATED since 2026-11-30 — a title-only row
in text.news carries no content, and the user asked for gov.cn items to load
as regular articles), and visits every in-scope title's article detail link
to fetch its body. Detail pages are cached as ``.md`` files (one per article,
keyed by the URL content slug) so subsequent runs only fetch new articles.

The body extraction keeps CONTENT IMAGES: every ``<img>`` inside the body
container becomes an absolutized ``<img src="…"/>`` tag inline in the text
(the builds.text image→text phase gates them through the jev vision read and
OCR — the same 图片文字 pipeline as the zhihu content images). Page chrome
(logos, icons — all OUTSIDE the body container) never enters.

Anti-bot behaviour (browser-fingerprint rotation, ``random`` query param,
host-blocking detection, sleep cadence) is provided by the shared
``AntiBotProxy`` from ``downloads._common``; pacing (sleep, jitter, timeouts,
retry policy) comes from the crawl binding's service external_request_config
JSON row (``downloads.macro.gov.articles``, sleep_sec=90).

Outputs (under ``temps/gov_news/``):

  * ``articles/<slug>.md`` — per-article detail with YAML front-matter
    (pub_date, title, url, author, industries, broadmarkets) + body text.
  * ``articles_index.csv`` — ``pub_date,title,url,industries,broadmarkets,
    detail_file,status`` for every scanned title (newest-first).

Usage::

    python -m downloads.macro.gov.articles                       # resume crawl (the .md cache decides)
    python -m downloads.macro.gov.articles --start-date 2025-01-01
    python -m downloads.macro.gov.articles --max-articles 5       # test run
    python -m downloads.macro.gov.articles --force                # full re-crawl

The entry point is the :class:`GovArticlesDownload` DownloadJob — the former
``main()`` body is its ``run()`` and the crawl orchestration lives on the
:class:`GovArticlesFetcher` class (``download_articles`` + ``fetch_detail``);
the pure keyword/slug/HTML/markdown helpers stay module-level.

One crawl per gov-family LIST: the per-list identity (output dir, titles CSV,
Referer, keyword gate, resume mode, anti-bot service row, host, slug
patterns) is a set of class attributes on :class:`GovArticlesFetcher` — this
module's own binding is the 政策解读 list; the sibling lists (最新政策,
要闻, ndrc 新闻发布) bind theirs in subclasses declared next to their
``SourceConfig`` in :mod:`downloads.macro.gov.news`. A new list is a
subclass, never a branch in the crawl.
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString

# Make the project root importable when this module is executed directly.
_PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from downloads._common import (  # noqa: E402
    AntiBotProxy,
    COMMON_BASE_HEADERS,
    DEFAULT_START_DATE,
    DownloadJob,
    antibot_config_for,
    build_default_session,
    resolve_out_dir,
    retry_policy_for,
    service_urls,
    setup_logger,
    sleep_sec_for,
)
from _common.keyword_maps import load_keyword_maps  # noqa: E402
from _common.labels import KW_CATEGORY_TYPE_CODE, KW_THEME_CODE  # noqa: E402
from downloads.macro.gov.main_gov import latest_csv_date, read_csv_rows  # noqa: E402

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------
SERVICE = "downloads.macro.gov.articles"

# Endpoint URLs — the service's external_request_config JSON row (urls
# object) is the single source; a missing role raises at the point of use.
URLS = service_urls(SERVICE)
GOV_HOST = URLS["gov_host"]
GOV_LIST_URL = URLS["gov_list_url"]
OUTPUT_DIRNAME = "gov_news"
ARTICLES_SUBDIR = "articles"
INDEX_FILENAME = "articles_index.csv"
TITLES_FILENAME = "gov_news_titles.csv"
GOV_MIN_VALID_BYTES = 200
# Anti-bot sleep between requests — resolved at run time from the binding's
# service external_request_config JSON row (this service's row: sleep_sec=90),
# overridable per-run with --sleep-sec.

# URL slug extractor: content_7077850.htm -> content_7077850
_RE_SLUG = re.compile(r"content_(\d+)\.htm")
# Detail-page body / title / date / source selectors (tried in order).
_BODY_SELECTORS = ["#zoom", ".pages_content", ".TRS_Editor", "div.content", "td.Normal"]
_TITLE_SELECTORS = ["h1", "h2", ".tit", ".title"]
_DATE_SELECTORS = [".pages-date", ".date", ".time", ".pub_date"]
# The 来源 element (ndrc.gov.cn carries "来源：<span>价格司</span>" in
# .ly.laiyuantext; gov.cn pages carry it inside the date block — the
# date_raw path covers those, this one is the explicit fallback).
_AUTHOR_SELECTORS = [".laiyuantext", ".article-source", ".source", "#source"]
# The [IMG:<abs-url>] text marker the body walker writes in place of each
# content <img> (survives _clean_text; rewritten to a minimal <img/> tag at
# the end so the builds.text image phase's <img> extraction finds it).
_IMG_MARKER_RE = re.compile(r"\[IMG:([^\]]+)\]")

INDEX_COLUMNS = [
    "pub_date", "title", "url",
    "industries", "broadmarkets",
    "detail_file", "status",
]

logger = setup_logger("gov_articles")


# ----------------------------------------------------------------------------
# Keywords: load + reverse map
# ----------------------------------------------------------------------------
# Crawl selection uses industry + broadmarket keyword rows only: the
# market-description rows (下跌, 放量, …) are text-audit vocabulary, not
# crawl topics — matching them would broaden the crawl beyond policy
# coverage on a sleep_sec=90 anti-bot budget.
_CRAWL_TYPE_NAMES = {
    KW_CATEGORY_TYPE_CODE["industry"]: "industry",
    KW_CATEGORY_TYPE_CODE["broadmarket"]: "broadmarket",
}
_THEME_LABEL = {code: label for label, code in KW_THEME_CODE.items()}


def build_reverse_map_from_rows(
    rows: List[Tuple[str, int, Optional[str], Optional[int]]],
) -> Dict[str, List[Tuple[str, str]]]:
    """Build keyword -> [(type, category), ...] from static.keyword_maps rows.

    Industry rows carry the canonical industry_id (UPPERCASE — the former
    JSON's lowercase slug categories are gone); broadmarket rows decode
    their kw_theme code to the theme label. Market rows (type 1) are
    excluded (see _CRAWL_TYPE_NAMES). A keyword listed under several
    categories maps to a list of all of them.
    """
    rev: Dict[str, List[Tuple[str, str]]] = {}
    for row in rows:
        type_name = _CRAWL_TYPE_NAMES.get(row.category_type)
        if type_name is None:
            continue
        if type_name == "industry":
            # ck_keyword_maps_target guarantees industry_id NOT NULL here.
            assert row.industry_id is not None, \
                "industry keyword row without industry_id"
            category: str = row.industry_id
        else:
            category = _THEME_LABEL[row.category_code]
        rev.setdefault(row.keyword, []).append((type_name, category))
    return rev


def extract_categories(
    title: str,
    rev_map: Dict[str, List[Tuple[str, str]]],
) -> Dict[str, Set[str]]:
    """Scan *title* for keyword mentions; return {type: set(categories)}.

    Uses simple substring matching (``kw in title``). All keywords are 2+
    characters, so false positives on single chars are avoided.
    """
    matches: Dict[str, Set[str]] = {}
    for kw, cats in rev_map.items():
        if kw in title:
            for type_name, cat in cats:
                matches.setdefault(type_name, set()).add(cat)
    return matches


# ----------------------------------------------------------------------------
# Titles CSV reading
# ----------------------------------------------------------------------------
def read_titles_csv(csv_path: Path) -> List[Dict[str, str]]:
    """Read the gov_news_titles.csv into a list of row dicts."""
    if not csv_path.exists():
        raise FileNotFoundError(
            f"Titles CSV not found: {csv_path}. Run `python -m downloads.macro.gov.news` first."
        )
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


# ----------------------------------------------------------------------------
# Slug + cache helpers
# ----------------------------------------------------------------------------
def extract_slug(
    url: str,
    extra_patterns: Tuple[re.Pattern, ...] = (),
) -> Optional[str]:
    """Extract the content slug from a gov-family article URL.

    The gov.cn ``content_<id>.htm`` shape is the primary pattern (the
    cached-filename contract of the existing gov.cn ``.md`` trees);
    *extra_patterns* let a crawl binding add its own host's slug shape
    (ndrc.gov.cn: ``t20261126_1409082.html`` — its
    :class:`~downloads.macro.gov.ndrc.RE_DETAIL_SLUG`).
    """
    m = _RE_SLUG.search(url)
    if m:
        return m.group(1)
    for pattern in extra_patterns:
        m = pattern.search(url)
        if m:
            return m.group(1)
    return None


def detail_md_path(
    articles_dir: Path,
    url: str,
    extra_patterns: Tuple[re.Pattern, ...] = (),
) -> Optional[Path]:
    """Return the cached .md path for *url*, or None if no slug is parseable."""
    slug = extract_slug(url, extra_patterns)
    if not slug:
        return None
    return articles_dir / f"{slug}.md"


def is_cached(md_path: Optional[Path]) -> bool:
    """Return True if the detail .md file exists and is non-trivially sized."""
    if md_path is None or not md_path.exists() or not md_path.is_file():
        return False
    try:
        return md_path.stat().st_size >= GOV_MIN_VALID_BYTES
    except OSError:
        return False


# ----------------------------------------------------------------------------
# HTML parsing
# ----------------------------------------------------------------------------
def _select_element(soup: BeautifulSoup, selectors: List[str]) -> Optional[Any]:
    """Return the first matching element for any of *selectors*, or None."""
    for sel in selectors:
        el = soup.select_one(sel)
        if el:
            return el
    return None


def _select_text(soup: BeautifulSoup, selectors: List[str]) -> str:
    """Return the text of the first matching selector, or empty string."""
    el = _select_element(soup, selectors)
    if el:
        txt = el.get_text("\n", strip=True)
        if txt:
            return txt
    return ""


def _embed_body_images(container: Any, base_url: str) -> None:
    """Swap every ``<img>`` inside the body container for an
    ``[IMG:<abs-url>]`` text marker line (in place, reading order).

    The src is absolutized against *base_url* (the detail page URL —
    ndrc.gov.cn carries ``./W020261126378472103356_r75.jpg``-style
    relative srcs); non-downloadable srcs (``data:``, ``javascript:``,
    unresolvable-when-no-base-url) drop out. Page-chrome images (logos,
    icons) never reach this — they live outside the body container.
    The marker survives ``_clean_text`` and is rewritten to a minimal
    ``<img src="…"/>`` tag by :func:`parse_detail_html` so the
    builds.text image→text phase (jev gate + OCR) finds it.
    """
    for img in list(container.find_all("img")):
        src = (img.get("src") or "").strip()
        abs_src = urljoin(base_url, src) if src else ""
        if not abs_src.lower().startswith(("http://", "https://")):
            img.decompose()
            continue
        img.replace_with(NavigableString(f"\n[IMG:{abs_src}]\n"))


def _clean_text(s: str) -> str:
    """Normalise whitespace in extracted body text."""
    s = s.replace("\u3000", " ").replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def _parse_author_text(text: str) -> Optional[str]:
    """``来源：<span>价格司</span>``-style element text → the 来源 value.

    Requires the 来源 prefix (a bare element without it is metadata the
    selector list merely stumbled onto); splits on whitespace so
    trailing decoration (记者 bylines, 字号 blocks) drops off.
    """
    if not text:
        return None
    m = re.search(r"来源[::：]\s*(.+)", text, re.DOTALL)
    if not m:
        return None
    parts = [p.strip() for p in re.split(r"[\n\\n\s]+", m.group(1)) if p.strip()]
    return parts[0] or None


def parse_detail_html(html: str, base_url: str = "") -> Dict[str, str]:
    """Parse a gov-family article detail page into
    {title, body, date_raw, author}.

    The body keeps its content images as absolutized ``<img src="…"/>``
    tags inline (see :func:`_embed_body_images`); *base_url* (the detail
    page URL) resolves the relative srcs. ``author`` is the 来源 value
    from the explicit source element when the page carries one (ndrc),
    else empty — the gov.cn pages carry 来源 inside their date block and
    surface it through ``date_raw`` at load time.
    """
    soup = BeautifulSoup(html, "html.parser")
    title = _select_text(soup, _TITLE_SELECTORS)
    body_el = _select_element(soup, _BODY_SELECTORS)
    if body_el is not None:
        _embed_body_images(body_el, base_url)
        body = _IMG_MARKER_RE.sub(r'<img src="\1" />',
                                  _clean_text(body_el.get_text("\n", strip=True)))
    else:
        body = ""
    date_raw = _select_text(soup, _DATE_SELECTORS)
    author = _parse_author_text(_select_text(soup, _AUTHOR_SELECTORS)) or ""
    return {"title": title, "body": body, "date_raw": date_raw, "author": author}


def build_markdown(
    *,
    pub_date: str,
    title: str,
    url: str,
    industries: List[str],
    broadmarkets: List[str],
    detail: Dict[str, str],
    author: Optional[str] = None,
) -> str:
    """Build the .md content with YAML front-matter + body text."""
    lines: List[str] = []
    lines.append("---")
    lines.append(f"pub_date: {pub_date}")
    lines.append(f"title: {title!r}")
    lines.append(f"url: {url}")
    if author:
        lines.append(f"author: {author!r}")
    lines.append(f"industries: [{', '.join(industries)}]")
    lines.append(f"broadmarkets: [{', '.join(broadmarkets)}]")
    if detail.get("date_raw"):
        lines.append(f"date_raw: {detail['date_raw']!r}")
    lines.append("---")
    lines.append("")
    lines.append(f"# {title}")
    lines.append("")
    lines.append(f"- Pub date: **{pub_date}**")
    if author:
        lines.append(f"- 来源: {author}")
    lines.append(f"- Industries: {', '.join(industries) or '-'}")
    lines.append(f"- Broadmarkets: {', '.join(broadmarkets) or '-'}")
    lines.append(f"- Source: {url}")
    lines.append("")
    lines.append("## Body")
    lines.append("")
    lines.append(detail.get("body") or "(body extraction failed)")
    lines.append("")
    return "\n".join(lines)


# ----------------------------------------------------------------------------
# Index CSV
# ----------------------------------------------------------------------------
def write_index_csv(rows: List[Dict[str, str]], out_path: Path) -> None:
    """Write the articles index CSV."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=INDEX_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


# ----------------------------------------------------------------------------
# Main orchestrator — the GovArticlesFetcher crawl engine
# ----------------------------------------------------------------------------
class GovArticlesFetcher:
    """The gov.cn 政策解读 article-detail crawl engine — the former
    ``download_articles`` / ``fetch_detail`` functions as methods.
    Stateless: sessions and proxies are built per run.

    Class attributes carry the crawl's LIST binding — a subclass (one per
    gov.cn title list) overrides them:

    Attributes:
        output_dirname: the source's output dir under ``temps/``.
        titles_filename: the title list the crawl reads (in that dir).
        list_url: the list page — the Referer of every detail fetch.
        host: the host the loop's block-check probes (the list's own
            host — the ndrc binding crawls ndrc.gov.cn pages).
        service_name: the external_request_config row pacing resolves
            from (sleep/jitter/timeouts/retry/anti-bot toggles) — the
            crawl binding's own service, not a shared constant.
        slug_patterns: extra URL-slug patterns for the ``.md`` cache
            filenames (the gov.cn ``content_<id>`` shape is built in;
            ndrc binds its ``t20YYMMDD_<id>`` pattern).
        crawl_matched_only: True = crawl only titles hitting a crawl
            keyword; False = crawl every in-scope title (the keyword
            categories still ride the ``.md`` front-matter). UNGATED
            everywhere since 2026-11-30 — a title-only row in text.news
            carries no content and the user asked for gov-family items
            to load as regular articles.
        resume_by_cache: True = rescan every title each run and let the
            ``.md`` cache skip the fetched ones, so an interrupted backfill
            resumes by itself (uncached titles are the backlog); False =
            the incremental index floor (only titles on/after the index's
            latest ``pub_date`` are scanned).
        crawl_start_default: the list's default crawl-start floor (None =
            ``DEFAULT_START_DATE``). A list whose source is a full ARCHIVE
            pins a recency horizon here so its first fill does not crawl
            the whole history — older titles stay title-only in text.news
            (最新政策 pinned 2026-01-01, user-directed 2026-11-28; 政策解读
            and ndrc 新闻发布 joined that horizon 2026-11-30). An
            explicit ``--start-date`` still overrides.
        index_floor_lookback_days: days subtracted from the incremental
            index floor so titles that reached the list BACK-DATED below
            the floor are still scanned (measured gov.cn list lags up to
            15 days); cached ``.md`` files make the widened window free.
            ``--index-floor-lookback-days`` overrides per run. Unused by
            resume-mode bindings.
    """

    output_dirname: str = OUTPUT_DIRNAME
    titles_filename: str = TITLES_FILENAME
    list_url: str = GOV_LIST_URL
    host: str = GOV_HOST
    service_name: str = SERVICE
    slug_patterns: Tuple[re.Pattern, ...] = ()
    crawl_matched_only: bool = False
    resume_by_cache: bool = True
    crawl_start_default: Optional[str] = "2026-01-01"
    index_floor_lookback_days: int = 21

    # ------------------------------------------------------------------------
    # Detail fetcher
    # ------------------------------------------------------------------------
    def fetch_detail(
        self,
        session: Any,
        proxy: AntiBotProxy,
        url: str,
        *,
        max_retries: int = 2,
    ) -> Optional[str]:
        """Fetch a gov.cn article detail page HTML via the anti-bot proxy.

        Returns the HTML string, or None on hard failure. Retries on transient
        network errors with exponential backoff (max_retries / backoff base from
        the service's external_request_config JSON row, former inline constants
        as fallback); the proxy handles fingerprint rotation, the ``random``
        query param, host-blocking detection, and the inter-request sleep
        cadence (its timeouts come from the JSON row).
        """
        headers = dict(COMMON_BASE_HEADERS)
        headers["Referer"] = self.list_url

        # Retry policy from the binding's service external_request_config
        # JSON row (max_retries=2, retry_backoff_sec=1); the former inline
        # constants apply when the row omits them.
        row_max_retries, row_backoff_sec = retry_policy_for(self.service_name)
        if row_max_retries is not None:
            max_retries = row_max_retries
        backoff_sec: float = row_backoff_sec if row_backoff_sec is not None else 1.0

        for attempt in range(1, max_retries + 1):
            if proxy.is_blocked(url):
                logger.error("  host blocked, aborting detail fetch: %s", url)
                return None
            resp = proxy.get(
                session, url,
                headers=headers,
                logger=logger, log_tag="  ",
            )
            if resp is None:
                logger.warning("  detail fetch failed (attempt %d/%d): %s", attempt, max_retries, url)
                if attempt < max_retries:
                    import time
                    time.sleep(min(backoff_sec * 2 ** attempt, 30))
                continue
            if len(resp.content) < GOV_MIN_VALID_BYTES:
                logger.warning("  detail too small (%d bytes): %s", len(resp.content), url)
                return None
            resp.encoding = resp.apparent_encoding or "utf-8"
            return resp.text

        return None

    def download_articles(
        self,
        *,
        out_root: Optional[str] = None,
        start_date: Optional[str] = None,
        sleep_sec: Optional[float] = None,
        max_articles: Optional[int] = None,
        force: bool = False,
        titles_csv: Optional[str] = None,
        index_floor_lookback_days: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Scan the list's titles and crawl the detail pages in scope.

        By default the run is **incremental** and the scope is the class's
        LIST binding (see the class attributes — keyword gate, resume mode,
        the crawl-start floor and the index-floor lookback included):

        * ``resume_by_cache = False`` (the 政策解读 default): when
          ``articles_index.csv`` already exists, only matched titles on/after
          its latest ``pub_date`` minus ``index_floor_lookback_days`` are
          scanned (same-day additions are re-checked; the lookback re-reaches
          titles that arrived back-dated below the floor; cached ``.md``
          files skip re-fetches).
        * ``resume_by_cache = True``: every title on/after the crawl-start
          floor (``start_date`` / ``crawl_start_default``) is scanned and
          the ``.md`` cache decides — already-fetched files skip, every
          uncached one is fetched, so a run that ends early (cap, host
          block, interrupt) leaves the rest as the next run's backlog.

        ``--force`` re-scans all titles and re-fetches every matched detail page.

        *sleep_sec* defaults to the service's external_request_config JSON row
        (sleep_sec); an explicit value overrides only that base sleep.

        Returns a summary dict with counts and output paths.
        """
        out_dir = resolve_out_dir(str(Path(__file__).resolve()), self.output_dirname, out_root)
        articles_dir = out_dir / ARTICLES_SUBDIR
        index_path = out_dir / INDEX_FILENAME
        csv_path = Path(titles_csv) if titles_csv else out_dir / self.titles_filename

        start = datetime.strptime(
            start_date or self.crawl_start_default or DEFAULT_START_DATE,
            "%Y-%m-%d").date()

        # Pacing from the binding's service external_request_config JSON row
        # (sleep_sec, sleep_jitter, timeouts, anti-bot toggles); an explicit
        # sleep_sec overrides the row's base sleep only.
        if sleep_sec is None:
            sleep_sec = sleep_sec_for(self.service_name)

        # Incremental state: latest pub_date already present in the index CSV,
        # widened by the lookback so back-dated arrivals below the floor are
        # still scanned (resume_by_cache lists have no floor — the cache is
        # the state).
        index_floor: Optional[date] = None
        if not force and not self.resume_by_cache:
            crawled_floor = latest_csv_date(read_csv_rows(index_path))
            if crawled_floor is not None:
                lookback = (index_floor_lookback_days
                            if index_floor_lookback_days is not None
                            else self.index_floor_lookback_days)
                if lookback > 0:
                    index_floor = crawled_floor - timedelta(days=lookback)
                    logger.info(
                        "Incremental: index has data up to %s — scanning back %dd to %s "
                        "(back-dated arrivals; cached .md files skip)",
                        crawled_floor, lookback, index_floor)
                else:
                    index_floor = crawled_floor
                    logger.info("Incremental: index has data up to %s — only newer titles scanned",
                                crawled_floor)
        elif not force:
            logger.info("Resume mode: every title scanned, cached .md files skip — the uncached ones are the backlog")

        # 1. Load keyword rows + build reverse map
        rows = load_keyword_maps()
        rev_map = build_reverse_map_from_rows(rows)
        type_industry = KW_CATEGORY_TYPE_CODE["industry"]
        type_broadmarket = KW_CATEGORY_TYPE_CODE["broadmarket"]
        logger.info(
            "Loaded %d keywords (%d industry rows, %d broadmarket rows) "
            "from static.keyword_maps",
            len(rev_map),
            sum(1 for r in rows if r.category_type == type_industry),
            sum(1 for r in rows if r.category_type == type_broadmarket),
        )

        # 2. Read titles CSV
        titles = read_titles_csv(csv_path)
        logger.info("Read %d titles from %s", len(titles), csv_path.name)

        # 3. Scan titles (keyword gate per the list binding), filter to start_date + matched
        matched: List[Tuple[Dict[str, str], Dict[str, Set[str]]]] = []
        for row in titles:
            pd = datetime.strptime(row["pub_date"], "%Y-%m-%d").date()
            if pd < start:
                continue
            if index_floor is not None and pd < index_floor:
                continue
            cats = extract_categories(row.get("title", ""), rev_map)
            if self.crawl_matched_only and not cats:
                continue
            matched.append((row, cats))

        logger.info(
            "Matched %d / %d titles (start=%s, index_floor=%s, keyword_gate=%s)%s",
            len(matched), len(titles), start,
            index_floor if index_floor is not None else "-",
            self.crawl_matched_only,
            f" — capping to {max_articles}" if max_articles else "",
        )

        # 4. Fetch detail pages for matched titles
        fetch_budget: Optional[int] = None
        if max_articles is not None and max_articles >= 0:
            if self.resume_by_cache:
                # Resume mode: the head of `matched` is mostly cached files, so
                # the cap counts ACTUAL fetch attempts, not titles scanned.
                fetch_budget = max_articles
            else:
                matched = matched[:max_articles]

        session = build_default_session()
        proxy = AntiBotProxy(replace(
            antibot_config_for(self.service_name), base_sleep_sec=sleep_sec,
        ))

        index_rows: List[Dict[str, str]] = []
        fetched = skipped_cached = failed = 0

        # Track runs of consecutively cached files between actual fetches so we
        # can emit a single concise summary line (date range + count) instead of
        # one INFO line per cached file. The run is flushed lazily when the next
        # fetch starts, or once at the end of the loop for any trailing tail.
        cached_run_start_date: Optional[str] = None
        cached_run_end_date: Optional[str] = None
        cached_run_count = 0

        def _flush_cached_run(idx: int, total: int, *, tail: bool = False) -> None:
            if cached_run_count == 0:
                return
            tag = "tail (no further fetch)" if tail else "before next fetch"
            logger.info(
                "[%d/%d] skipped %d cached files (%s -> %s) %s",
                idx, total, cached_run_count,
                cached_run_start_date, cached_run_end_date, tag,
            )

        try:
            for i, (row, cats) in enumerate(matched, 1):
                if proxy.is_blocked(self.host):
                    logger.warning("  host blocked — stopping at article %d/%d", i, len(matched))
                    break

                pub_date = row["pub_date"]
                title = row.get("title", "")
                url = row.get("url", "")
                industries = sorted(cats.get("industry", set()))
                broadmarkets = sorted(cats.get("broadmarket", set()))
                md_path = detail_md_path(articles_dir, url, self.slug_patterns)

                status = "no_slug"
                detail_file = ""

                if md_path is None:
                    # No parseable slug — can't cache; record as skipped.
                    logger.warning("[%d/%d] no slug: %s", i, len(matched), title[:50])
                elif not force and is_cached(md_path):
                    skipped_cached += 1
                    status = "cached"
                    detail_file = md_path.name
                    # Accumulate into the current cached run; the summary is
                    # emitted lazily when the next fetch starts (or at loop end).
                    if cached_run_count == 0:
                        cached_run_start_date = pub_date
                    cached_run_end_date = pub_date
                    cached_run_count += 1
                else:
                    # Actual fetch — first flush any cached run we just finished.
                    _flush_cached_run(i, len(matched))
                    cached_run_count = 0
                    cached_run_start_date = None
                    cached_run_end_date = None
                    if fetch_budget is not None and fetch_budget <= 0:
                        logger.info("  --max-articles %d reached — stopping "
                                    "(the uncached rest stays for the next run)",
                                    max_articles)
                        break
                    if fetch_budget is not None:
                        fetch_budget -= 1
                    logger.info("[%d/%d] %s fetching: %s",
                                i, len(matched), pub_date, title[:50])
                    html = self.fetch_detail(session, proxy, url)
                    if html is None:
                        failed += 1
                        status = "fetch_failed"
                        logger.warning("  fetch failed: %s", url)
                    else:
                        detail = parse_detail_html(html, base_url=url)
                        md_content = build_markdown(
                            pub_date=pub_date, title=title, url=url,
                            industries=industries, broadmarkets=broadmarkets,
                            detail=detail,
                            author=detail.get("author") or None,
                        )
                        md_path.parent.mkdir(parents=True, exist_ok=True)
                        md_path.write_text(md_content, encoding="utf-8")
                        fetched += 1
                        status = "fetched"
                        detail_file = md_path.name
                        logger.info("  saved %s (%d chars body)",
                                    md_path.name, len(detail.get("body", "")))

                index_rows.append({
                    "pub_date": pub_date,
                    "title": title,
                    "url": url,
                    "industries": ";".join(industries),
                    "broadmarkets": ";".join(broadmarkets),
                    "detail_file": detail_file,
                    "status": status,
                })
        except KeyboardInterrupt:
            logger.warning("Interrupted by user")

        # Flush any trailing cached run that had no subsequent fetch (e.g. all
        # remaining articles were already cached, or the run was interrupted).
        _flush_cached_run(len(matched), len(matched), tail=True)
        cached_run_count = 0

        # 5. Write index CSV (always, even on partial/interrupt)
        write_index_csv(index_rows, index_path)

        summary = {
            "matched": len(matched),
            "mode": "incremental" if index_floor is not None else "full",
            "index_floor": str(index_floor) if index_floor is not None else None,
            "fetched": fetched,
            "skipped_cached": skipped_cached,
            "failed": failed,
            "out_dir": str(out_dir),
            "articles_dir": str(articles_dir),
            "index_path": str(index_path),
            "start_date": str(start),
        }
        logger.info(
            "Done. matched=%d fetched=%d cached=%d failed=%d -> %s",
            len(matched), fetched, skipped_cached, failed, index_path.name,
        )
        return summary


# ----------------------------------------------------------------------------
# CLI — DownloadJob entry
# ----------------------------------------------------------------------------
class GovArticlesDownload(DownloadJob):
    """DownloadJob for the gov.cn article-detail crawler — the former
    ``main()`` body is ``run()`` verbatim (argparse moved to
    ``add_arguments``); the crawl itself is the GovArticlesFetcher held in
    ``__init__``."""

    description = "Crawl gov.cn 政策解读 article details (every title since the crawl floor)"
    component = "gov_articles"

    def __init__(self) -> None:
        super().__init__()
        self.fetcher = GovArticlesFetcher()

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--start-date", type=str, default=None,
                            help=f"Floor date YYYY-MM-DD. Default: the list binding's "
                                 f"crawl-start floor (None = {DEFAULT_START_DATE})")
        parser.add_argument("--sleep-sec", type=float, default=None,
                            help="Anti-bot sleep between requests (s). "
                                 f"Default: external_request_config JSON for {SERVICE}")
        parser.add_argument("--max-articles", type=int, default=None,
                            help="Cap number of detail fetches (for testing). Default: no cap.")
        parser.add_argument("--index-floor-lookback-days", type=int, default=None,
                            help="Widen the incremental index floor by N days so back-dated "
                                 "arrivals below it are re-scanned (cached .md files skip). "
                                 "Default: the list binding's lookback (21). 0 = exact floor.")
        parser.add_argument("--out-root", type=str, default=None,
                            help="Output root dir. Default: <project>/temps/gov_news")
        parser.add_argument("--titles-csv", type=str, default=None,
                            help="Path to titles CSV. Default: <out_root>/gov_news_titles.csv")
        parser.add_argument("--force", action="store_true",
                            help="Force re-fetch of all matched detail pages even if cached.")

    def run(self) -> None:
        """One crawl cycle — the former ``main()`` body (argparse parsing is
        owned by the base template methods)."""
        summary = self.fetcher.download_articles(
            out_root=self.args.out_root,
            start_date=self.args.start_date,
            sleep_sec=self.args.sleep_sec,
            max_articles=self.args.max_articles,
            force=self.args.force,
            titles_csv=self.args.titles_csv,
            index_floor_lookback_days=self.args.index_floor_lookback_days,
        )
        logger.info(summary)


if __name__ == "__main__":
    GovArticlesDownload().execute()
