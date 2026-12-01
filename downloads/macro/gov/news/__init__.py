"""Download gov-family policy news title lists + crawl article details.

This is the single entry point for the gov.cn macro-news pipeline. Running
``python -m downloads.macro.gov.news`` executes the internal steps in order,
reusing the same ``--start-date`` / ``--sleep-sec`` / ``--force`` / ``--out-root``
flags for all of them (mirroring the convention used by ``pboc.repo_news`` and
``analysis.market_beta``, where internal steps share one CLI surface). The
title lists come first (cheap), the detail crawls last (they carry the
anti-bot sleep):

  1. **gov.news** — fetch the 政策解读 title list from gov.cn (single
     ``ZCJD_QZ.json`` fetch; full backfill to 2020-01-01 in one shot) and
     write ``temps/gov_news/gov_news_titles.csv``.
  2. **gov.ndrc** — paginate the ndrc.gov.cn 新闻发布 list (HTML pagination,
     stops at the start-date floor) and write ``temps/ndrc_news/ndrc_news_titles.csv``.
  3. **gov.policy** — fetch the 最新政策 title list (the policy DOCUMENTS —
     国务院 / 部门文件; single ``ZUIXINZHENGCE.json`` fetch, back to 2020) and
     write ``temps/gov_policy/gov_policy_titles.csv``.
  4. **gov.yaowen** — fetch the 要闻 title list (State Council top news; single
     ``YAOWENLIEBIAO.json`` fetch — a rolling ~4-week window, so this list has
     no deep history) and write ``temps/gov_yaowen/gov_yaowen_titles.csv``.
  5. **article crawls** — per list, scan its titles CSV and crawl the detail
     pages in scope (anti-bot + sleep, .md caching), writing
     ``articles_index.csv`` + per-article ``.md`` files under the list's dir.
     Every crawl is UNGATED (every in-scope title fetched; the keyword
     categories still ride the .md front-matter) and resume-mode (the .md
     cache decides — each run fetches only the missing remainder, so a
     tier-cap/interrupt leaves the rest as the next run's backlog): 政策解读
     and 最新政策 pin the crawl-start floor to 2026-01-01 (both lists are
     full ARCHIVES back to 2020 — an unbounded fill is ~1,100 + ~1,000
     fetches ≈ a day each at the 90s cadence; older titles stay title-only
     in text.news, user-directed 2026-11-28), 要闻 crawls every title (its
     list is a rolling ~4-week window; tv.cctv.com video links carry no
     content slug and stay title-only), and ndrc 新闻发布 crawls every
     title since its own 2026-01-01 floor against the NDRC host + service
     row (2026-11-30 — before it, ndrc was titles-only in text.news).

Each step can be skipped via ``--skip-news`` / ``--skip-ndrc`` /
``--skip-policy`` / ``--skip-yaowen`` / ``--skip-articles``.
``--max-articles N`` caps the article crawls (for testing; in resume mode it
counts actual fetch attempts).

By default every step is **incremental** — only the latest missing dates are
checked against what the output files already contain:

  * gov.news — if ``gov_news_titles.csv`` exists, only items on/after its
    latest ``pub_date`` are parsed (merged back, deduped by URL).
  * gov.ndrc — pagination stops at the last date already available in
    ``ndrc_news_titles.csv`` instead of paging back to 2020-01-01.
  * article crawls (政策解读 / 最新政策 / 要闻 / ndrc 新闻发布) — resumable
    by cache: every in-scope title is scanned, cached ``.md`` files skip,
    the uncached ones are the backlog (see step 5). The same CSV-floor
    merge as gov.news applies to each title-list step.

``--force`` purges the incremental state and does a full backfill / re-crawl.

The three gov.cn lists share ONE record shape (``TITLE`` / ``URL`` /
``DOCRELPUBTIME``), so they share the fetcher, the row parser and the detail
parser — each list is a :class:`SourceConfig` plus a
:class:`GovArticlesFetcher` subclass binding the crawl to it.

The entry point is the :class:`GovNewsDownload` DownloadJob — the former
``main()`` body is its ``run()`` (argparse moved to ``add_arguments``) and
the gov.cn JSON fetch moved onto the :class:`GovNewsFetcher` class (body
unchanged); the pure row parser stays module-level.
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

# Make the project root importable when this module is executed directly.
_PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from downloads._common import (  # noqa: E402
    COMMON_BASE_HEADERS,
    DEFAULT_START_DATE,
    DownloadJob,
    resolve_out_dir,
    retry_policy_for,
    service_urls,
)
from downloads.macro.gov.main_gov import (  # noqa: E402
    SourceConfig,
    download_source,
    parse_date_str,
    setup_logger,
)
from downloads.macro.gov.ndrc import (  # noqa: E402
    CONFIG as NDRC_CONFIG,
    NDRC_HOST,
    RE_DETAIL_SLUG,
    GovNdrcFetcher,
    parse_ndrc_items,
)
from downloads.macro.gov.articles import GovArticlesFetcher  # noqa: E402

# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------
SERVICE = "downloads.macro.gov.news"

# Endpoint URLs — the service's external_request_config JSON row (urls
# object) is the single source; a missing role raises at the point of use.
URLS = service_urls(SERVICE)
GOV_JIEDU_LIST_URL = URLS["gov_jiedu_list_url"]
GOV_JIEDU_JSON_URL = URLS["gov_jiedu_json_url"]
GOV_ZUIXIN_LIST_URL = URLS["gov_zuixin_list_url"]
GOV_ZUIXIN_JSON_URL = URLS["gov_zuixin_json_url"]
GOV_YAOWEN_LIST_URL = URLS["gov_yaowen_list_url"]
GOV_YAOWEN_JSON_URL = URLS["gov_yaowen_json_url"]

#: 政策解读 — the policy INTERPRETATIONS (text.news source ``gov``).
CONFIG = SourceConfig(
    name="gov_news",
    list_url=GOV_JIEDU_LIST_URL,
    out_dirname="gov_news",
    csv_filename="gov_news_titles.csv",
    list_json_url=GOV_JIEDU_JSON_URL,
)
#: 最新政策 — the policy DOCUMENTS (国务院 / 部门文件; text.news source
#: ``gov_policy``).
POLICY_CONFIG = SourceConfig(
    name="gov_policy",
    list_url=GOV_ZUIXIN_LIST_URL,
    out_dirname="gov_policy",
    csv_filename="gov_policy_titles.csv",
    list_json_url=GOV_ZUIXIN_JSON_URL,
)
#: 要闻 — the State Council's top news (text.news source ``gov_yaowen``).
YAOWEN_CONFIG = SourceConfig(
    name="gov_yaowen",
    list_url=GOV_YAOWEN_LIST_URL,
    out_dirname="gov_yaowen",
    csv_filename="gov_yaowen_titles.csv",
    list_json_url=GOV_YAOWEN_JSON_URL,
)

logger = setup_logger("gov_news")


# ----------------------------------------------------------------------------
# Parser
# ----------------------------------------------------------------------------
def parse_gov_items(raw_items: List[Dict[str, Any]], start: date) -> List[Dict[str, str]]:
    """Filter *raw_items* to those on/after *start*, returning CSV rows.

    Each row is ``{"pub_date", "title", "url"}``. Items with an unparseable
    date or empty title are dropped. The orchestrator dedupes by URL and sorts.
    """
    rows: List[Dict[str, str]] = []
    for it in raw_items:
        title = (it.get("TITLE") or "").strip()
        url = (it.get("URL") or "").strip()
        d = parse_date_str(it.get("DOCRELPUBTIME"))
        if not title or d is None:
            continue
        rows.append({
            "pub_date": d.strftime("%Y-%m-%d"),
            "title": title,
            "url": url,
        })
    return rows


# ----------------------------------------------------------------------------
# Fetcher
# ----------------------------------------------------------------------------
class GovNewsFetcher:
    """The gov.cn 政策解读 JSON fetcher — the former ``fetch_gov_json``
    function as a method with unchanged body. Stateless: session and proxy
    are built per run by the orchestrator."""

    def fetch_gov_json(
        self,
        session: Any,
        proxy: Any,
        config: SourceConfig,
        floor: Optional[date] = None,
    ) -> Optional[List[Dict[str, Any]]]:
        """Fetch one gov.cn list's title JSON via the shared anti-bot proxy.

        The endpoint is ``config.list_json_url`` (every gov.cn list — 政策解读,
        最新政策, 要闻 — exposes one; the same TITLE / URL / DOCRELPUBTIME
        shape, so this one fetcher serves them all).

        Returns the parsed list of items, or None on hard failure. Retries on
        transient network errors with exponential backoff (max_retries / backoff
        base from the service's external_request_config JSON row, former inline
        constants as fallback); the proxy handles browser-fingerprint rotation,
        the ``random`` query param, host-blocking detection, and the
        inter-request sleep cadence.

        *floor* (last pub_date already in the CSV) is unused here — the list is a
        single JSON fetch that always returns everything; the orchestrator applies
        the incremental date floor at parse time.
        """
        if not config.list_json_url:
            raise ValueError(
                f"{config.name}: SourceConfig.list_json_url is not set — the "
                f"JSON fetch needs the list's endpoint"
            )
        json_url: str = config.list_json_url
        headers = dict(COMMON_BASE_HEADERS)
        headers["Referer"] = config.list_url

        # Retry policy from the service's external_request_config JSON row
        # (max_retries=3, retry_backoff_sec=1); the former inline constants
        # apply when the row omits them.
        row_max_retries, row_backoff_sec = retry_policy_for(SERVICE)
        max_retries: int = row_max_retries if row_max_retries is not None else 3
        backoff_sec: float = row_backoff_sec if row_backoff_sec is not None else 1.0
        for attempt in range(1, max_retries + 1):
            if proxy.is_blocked(json_url):
                logger.error("  host blocked, aborting JSON fetch")
                return None
            resp = proxy.get(
                session, json_url,
                headers=headers, logger=logger, log_tag="  ",
            )
            if resp is None:
                logger.warning("  JSON fetch failed (attempt %d/%d)", attempt, max_retries)
                time.sleep(min(backoff_sec * 2 ** attempt, 30))
                continue
            try:
                data = resp.json()
            except ValueError as e:
                logger.error("  JSON parse error: %s (body: %s)", e, resp.text[:200])
                return None
            if isinstance(data, list):
                return data
            logger.error("  unexpected JSON shape: %s", type(data).__name__)
            return None

        logger.error("  exhausted retries for JSON fetch")
        return None


# ----------------------------------------------------------------------------
# Per-list article crawls — the fetcher bound to one gov.cn list
# ----------------------------------------------------------------------------
class GovPolicyArticlesFetcher(GovArticlesFetcher):
    """The 最新政策 crawl: EVERY policy document since the crawl-start floor
    is fetched (a document's title alone says nothing about its content, so
    no keyword gate), in resume mode — the ``.md`` cache decides, so each
    run fetches only the missing remainder. ``crawl_start_default`` pins
    the floor to 2026-01-01 (user-directed 2026-11-28): the ZUIXINZHENGCE
    list is a full ARCHIVE back to 2020, and an unbounded first fill would
    crawl ~1,100 documents at the 90s cadence (~29h); documents older than
    the floor stay title-only in text.news (the loader reads them from the
    titles CSV). ``--start-date`` overrides the floor for a deeper fill."""

    output_dirname = POLICY_CONFIG.out_dirname
    titles_filename = POLICY_CONFIG.csv_filename
    list_url = POLICY_CONFIG.list_url
    crawl_matched_only = False
    resume_by_cache = True
    crawl_start_default = "2026-01-01"


class GovYaowenArticlesFetcher(GovArticlesFetcher):
    """The 要闻 crawl: every gov.cn-hosted item is fetched (the list's
    tv.cctv.com video links carry no content slug and stay title-only), in
    resume mode like the policy crawl."""

    output_dirname = YAOWEN_CONFIG.out_dirname
    titles_filename = YAOWEN_CONFIG.csv_filename
    list_url = YAOWEN_CONFIG.list_url
    crawl_matched_only = False
    resume_by_cache = True


class GovNdrcArticlesFetcher(GovArticlesFetcher):
    """The ndrc.gov.cn 新闻发布 crawl (2026-11-30 — before it, ndrc was
    titles-only in text.news): every title since the crawl-start floor is
    fetched in resume mode, against the NDRC host + service row (its own
    external_request_config: the same 90s anti-bot cadence) and the
    ``t20YYMMDD_<id>`` detail-slug shape (the ndrc module's
    ``RE_DETAIL_SLUG`` — the gov.cn ``content_<id>`` extractor is tried
    first and never matches these URLs). The floor is 2026-01-01 like the
    other archive-backed lists: the 新闻发布 list paginates back to 2020
    (~675 titles ≈ 17h at the 90s cadence) — older titles stay title-only
    in text.news. ``--start-date`` overrides."""

    output_dirname = NDRC_CONFIG.out_dirname
    titles_filename = NDRC_CONFIG.csv_filename
    list_url = NDRC_CONFIG.list_url
    host = NDRC_HOST
    service_name = "downloads.macro.gov.ndrc"
    slug_patterns = (RE_DETAIL_SLUG,)
    crawl_matched_only = False
    resume_by_cache = True
    crawl_start_default = "2026-01-01"


# ----------------------------------------------------------------------------
# CLI — single entry point orchestrating the title lists, then the crawls
# ----------------------------------------------------------------------------
class GovNewsDownload(DownloadJob):
    """DownloadJob for the gov.cn macro-news pipeline — the former ``main()``
    body is ``run()`` (argparse moved to ``add_arguments``); the steps'
    fetchers are held in ``__init__``.

    Holds the service's single-instance lock: the detail crawls can run for
    hours (a backfill at the anti-bot cadence), and a second invocation
    racing on the same output would double the request budget — an
    overlapping scheduled start skips instead (DownloadJob's convention).
    """

    description = ("gov.cn macro-news pipeline: 政策解读 / 最新政策 / 要闻 + ndrc "
                   "title lists, then the article detail crawls")
    component = "gov_news"
    service = SERVICE

    def __init__(self) -> None:
        super().__init__()
        self.fetcher = GovNewsFetcher()
        self.ndrc_fetcher = GovNdrcFetcher()
        self.articles_fetcher = GovArticlesFetcher()
        self.yaowen_articles_fetcher = GovYaowenArticlesFetcher()
        self.policy_articles_fetcher = GovPolicyArticlesFetcher()
        self.ndrc_articles_fetcher = GovNdrcArticlesFetcher()
        #: Per-step summaries, logged once at the end of the run.
        self.summaries: Dict[str, Any] = {}

    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--start-date", type=str, default=None,
                            help=f"Floor date YYYY-MM-DD. Default: {DEFAULT_START_DATE}")
        parser.add_argument("--sleep-sec", type=float, default=None,
                            help="Anti-bot sleep between requests (s). "
                                 f"Default: external_request_config JSON for {SERVICE}")
        parser.add_argument("--out-root", type=str, default=None,
                            help="Output root dir. Default: <project>/temps/<source>")
        parser.add_argument("--force", action="store_true",
                            help="Full backfill: re-fetch all pages / re-crawl all article details "
                                 "(default: incremental, only latest missing dates).")
        parser.add_argument("--skip-news", action="store_true",
                            help="Skip the gov.cn 政策解读 title-list step.")
        parser.add_argument("--skip-ndrc", action="store_true",
                            help="Skip the ndrc.gov.cn 新闻发布 title-list step.")
        parser.add_argument("--skip-articles", action="store_true",
                            help="Skip every gov.cn article detail-crawl step.")
        parser.add_argument("--skip-policy", action="store_true",
                            help="Skip the gov.cn 最新政策 steps (title list + detail crawl).")
        parser.add_argument("--skip-yaowen", action="store_true",
                            help="Skip the gov.cn 要闻 steps (title list + detail crawl).")
        parser.add_argument("--max-articles", type=int, default=None,
                            help="Cap article detail fetches per crawl (for testing; resume "
                                 "mode counts actual fetches). Default: no cap.")

    def _download_list(self, config: SourceConfig, label: str) -> Optional[str]:
        """One gov.cn title-list step (JSON fetch + parse + merge → CSV).

        Returns the titles CSV path for the list's detail crawl, or None
        when the fetch failed (the crawl then falls back to the list's
        default CSV path — a prior run's file may still exist)."""
        logger.info("=== %s ===", label)
        summary = download_source(
            config, self.fetcher.fetch_gov_json, parse_gov_items,
            service=SERVICE,
            out_root=self.args.out_root,
            start_date=self.args.start_date,
            sleep_sec=self.args.sleep_sec,
            force=self.args.force,
        )
        self.summaries[config.name] = summary
        return None if summary.get("failed") else summary.get("csv_path")

    def _crawl_articles(
        self, fetcher: GovArticlesFetcher, titles_csv: Optional[str], label: str,
    ) -> Dict[str, Any]:
        """Run one list's detail crawl; *titles_csv* is the list step's CSV
        path (None → the list's default path, used as is when its list step
        was skipped or failed)."""
        logger.info("--- %s: article detail crawl ---", label)
        if titles_csv is None:
            out_dir = resolve_out_dir("", fetcher.output_dirname, self.args.out_root)
            titles_csv = str(out_dir / fetcher.titles_filename)
            logger.info("  list step skipped or failed — using existing titles CSV: %s",
                        titles_csv)
        return fetcher.download_articles(
            out_root=self.args.out_root,
            start_date=self.args.start_date,
            sleep_sec=self.args.sleep_sec,
            max_articles=self.args.max_articles,
            force=self.args.force,
            titles_csv=titles_csv,
        )

    def run(self) -> None:
        """One pipeline cycle — the title lists first (cheap), the detail
        crawls last (they carry the anti-bot sleep)."""
        # --- Steps 1-4: title lists ---
        jiedu_csv: Optional[str] = None
        if not self.args.skip_news:
            jiedu_csv = self._download_list(
                CONFIG, "Step 1/5: gov.cn 政策解读 title list")
        ndrc_csv: Optional[str] = None
        if not self.args.skip_ndrc:
            logger.info("=== Step 2/5: ndrc.gov.cn 新闻发布 title list ===")
            ndrc_summary = download_source(
                NDRC_CONFIG, self.ndrc_fetcher.fetch_ndrc_pages, parse_ndrc_items,
                service="downloads.macro.gov.ndrc",
                out_root=self.args.out_root,
                start_date=self.args.start_date,
                sleep_sec=self.args.sleep_sec,
                force=self.args.force,
            )
            self.summaries["gov_ndrc"] = ndrc_summary
            ndrc_csv = None if ndrc_summary.get("failed") else ndrc_summary.get("csv_path")
        policy_csv: Optional[str] = None
        if not self.args.skip_policy:
            policy_csv = self._download_list(
                POLICY_CONFIG, "Step 3/5: gov.cn 最新政策 title list")
        yaowen_csv: Optional[str] = None
        if not self.args.skip_yaowen:
            yaowen_csv = self._download_list(
                YAOWEN_CONFIG, "Step 4/5: gov.cn 要闻 title list")

        # --- Step 5: article detail crawls, one per list, time-sensitive
        # first: 要闻 (the smaller rolling window), then the ndrc 新闻发布
        # (press releases — price adjustments et al), then 政策解读, then
        # 最新政策 (the long archive backfill). Each crawl is resume-mode:
        # a tier-cap / interrupt leaves the uncached rest as the backlog. ---
        if not self.args.skip_articles:
            logger.info("=== Step 5/5: gov.cn / ndrc article detail crawls ===")
            self.summaries["gov_yaowen_articles"] = self._crawl_articles(
                self.yaowen_articles_fetcher, yaowen_csv, "要闻")
            self.summaries["gov_ndrc_articles"] = self._crawl_articles(
                self.ndrc_articles_fetcher, ndrc_csv, "NDRC 新闻发布")
            self.summaries["gov_articles"] = self._crawl_articles(
                self.articles_fetcher, jiedu_csv, "政策解读")
            self.summaries["gov_policy_articles"] = self._crawl_articles(
                self.policy_articles_fetcher, policy_csv, "最新政策")

        logger.info(self.summaries)


if __name__ == "__main__":
    GovNewsDownload().execute()
