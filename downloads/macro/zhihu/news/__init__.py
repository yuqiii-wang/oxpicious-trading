"""Download Zhihu search results for daily A-share market commentary.

Each run queries the Zhihu content search API with::

    如何看待{year}年{month}月{day}日A股市场行情？

for a set of target biz dates and stores the (filtered) response under
``temps/zhihu_news/``. Targets (newest-first):

  * **Tomorrow** (next trading day after today) -> ``<keyword>_tmr_forcast_<today>.json``
  * **Today** (only if a trading day)           -> ``<keyword>_tday_snapshot_<today>.json``
  * **Last ``--lookback`` biz days** (default 5) -> ``<keyword>_<biz-date>.json``,
    force-refreshed every run so late-arriving posts overwrite the file.
  * **Older biz dates** back to ``--start-date`` (default 2020-01-01) ->
    ``<keyword>_<biz-date>.json``, skipped when a valid cached file exists.
  * **Big-drop / big-rise days** (``big_moves.py``; skip with
    ``--no-big-mv``) -> the dates the watched index (``--big-mv-code``,
    default 000001 上证指数) moved >= ``--big-mv-pct`` (2%) get EXTRA
    asks beyond the daily one — cause / reaction / sectors / drivers /
    outlook, more of them the bigger the move. One
    ``<keyword>_bigmv_<date>_q<n>.json`` per ask; the lookback dates
    force-refresh, older ones cache-skip.
  * **Weekly / monthly windows** (``periods.py``; skip with
    ``--no-weekly`` / ``--no-monthly``) -> one
    ``<keyword>_weekly_<key>.json`` / ``<keyword>_monthly_<key>.json`` per
    calendar week / month back to ``--start-date`` (the 本周行情复盘 /
    月度总结 reviews the daily question never asks about). A window
    force-refreshes until ``grace`` days after its last day, then
    cache-skips.
  * **Latest-news ask** (one per run; skip with ``--no-latest``) -> the
    date-less ``LATEST_QUERY`` (大摩，路透社，彭博社最新消息 — the
    Morgan Stanley / Reuters / Bloomberg commentary the dated daily
    question never surfaces), saved to ``<keyword>_latest_<today>.json``
    and re-fetched every run like the tmr/tday snapshots. The query embeds
    NO date, so its items cannot be validated against a biz date — they
    are accepted against a RECENCY window instead (last
    ``LATEST_RECENT_DAYS`` calendar days, never future-dated).

Historical (cache-skip) targets fetch at most ``--backfill-cap`` (40)
misses per run — the rest defer to the next run, so a new target family
trickles into the nightly crawl instead of holding it for a day.

When an API call is rejected / fails (returns ``None``), an empty JSON with
the required filename (containing ``target_date`` and empty ``items``) is
written so that ``is_cached`` can skip the target on future runs — this keeps
the cache-skip backfill compatible with permanent API rejections.

``_tmr_forcast_`` / ``_tday_snapshot_`` files are keyed by the run date (today) and are
re-fetched every run; ``_<biz-date>_`` files are keyed by the target date.

Response items are validated against the target biz date using **both** the
title date and the ``EditTime`` publish/update timestamp: the search keyword
embeds a date, so fuzzy matches frequently return posts about the same
month/day in an adjacent year, or about a different day entirely. An item is
kept only if its title date exactly matches the target (or has no parseable
date) **and** its ``EditTime`` date falls in the same year within
±``EDIT_TIME_TOLERANCE_DAYS`` (default 3) of the target. Title-date rejections
are classified as ``year_off_by_one`` / ``year_mismatch`` / ``month_mismatch``
/ ``day_mismatch``; ``EditTime`` rejections as ``edit_time_year_off_by_one``
/ ``edit_time_year_mismatch`` / ``edit_time_out_of_window``. Every path
also drops an item whose ``EditTime`` date lies AFTER today (``future_dated``
— a scheduled / wrong stamp is a fake date; builds.text keeps a matching
guard at load). Weekly / monthly items are validated against their WINDOW
instead (``validate_window_items``): a title date must fall inside it and
the ``EditTime`` date inside it plus the kind's grace (weekly 1 day,
monthly 5 — reviews land just after the period closes).

Usage::

    python -m downloads.macro.zhihu.news                          # tmr + tday + latest + last 5 + older(2020-01-01..) + big-move + weekly/monthly
    python -m downloads.macro.zhihu.news --lookback 10            # force-refresh last 10 biz days
    python -m downloads.macro.zhihu.news --start-date 2024-01-01 # extend older backfill floor
    python -m downloads.macro.zhihu.news --force                  # also force-refresh older targets
    python -m downloads.macro.zhihu.news --no-weekly --no-monthly # daily + big-move asks only
    python -m downloads.macro.zhihu.news --no-latest              # skip the 大摩/路透/彭博 latest-news ask
    python -m downloads.macro.zhihu.news --backfill-cap 0         # fetch every uncached historical target this run
    python -m downloads.macro.zhihu.news --question "…如何解读？" [--author NAME]  # one-off search

Anti-bot behaviour (browser-fingerprint rotation, ``random`` query param,
host-blocking detection, sleep cadence) is provided by the shared
``AntiBotProxy`` from ``downloads._common``. Trading days are enumerated
via ``_common._holidays_and_weekdays`` so holidays and weekends are skipped.
API credentials are read from ``ZHIHU_API_KEY`` in the project-root ``.env``.

**One-off question mode** (``--question``): searches the same content API
with the raw question text instead of the scheduled daily query — this is
what the dataviz News page's question bar drives (source routed by the API
layer; ``--author`` optionally narrows the returned items). The API caps
Count at 10 and cannot paginate, so the question also searches under its
segmented keyword variants (≤ ``QUESTION_MAX_QUERIES`` requests) and the
pooled items dedupe by ContentID/URL with the freshest EditTime winning;
future-dated items (EditTime after today) drop as fake dates. Items are NOT
otherwise date-validated (no date is embedded in the query) and the
artifact is stored like any other zhihu JSON
(``search_<question>_<md5>_<today>.json``) so the next ``builds.text`` run
ingests it into the corpus. The parsed result is additionally echoed on
stdout as a marker-prefixed JSON envelope (``SEARCH_RESULT_MARKER``) for
the API layer to parse — stdout also carries the logger stream, hence the
marker.

The entry point is the :class:`ZhihuNewsDownload` DownloadJob — the former
``main()`` body is its ``run()`` (argparse moved to ``add_arguments`` /
``apply_args``) and the download/question-search/API-call functions became
methods; the pure parsers, constants and persistence helpers stay
module-level, and the per-item comments fetch moved onto the
:class:`ZhihuCommentsFetcher` class — ``fetch_item_comments`` keeps a
module-level shim with its exact signature (the import surface
``builds.text.backfill_comments`` uses).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
import time
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

# Make the project root importable when this module is executed directly
# (``python downloads/macro/zhihu/news/__init__.py``) as well as imported as
# a package. ``__file__`` is downloads/macro/zhihu/news/__init__.py, so
# parents[4] is the project root.
_PROJECT_ROOT = Path(__file__).resolve().parents[4]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import requests  # noqa: E402

from downloads._common import (  # noqa: E402
    AntiBotProxy,
    DEFAULT_START_DATE,
    DownloadJob,
    antibot_config_for,
    resolve_out_dir,
    retry_policy_for,
    service_urls,
    setup_logger,
    sleep_sec_for,
)
from _common._holidays_and_weekdays import (  # noqa: E402
    business_days,
    is_trading_day,
    last_business_day,
    next_business_day,
)
from downloads.macro.zhihu.news import big_moves, periods  # noqa: E402
from downloads.macro.zhihu.news.data_definitions import (  # noqa: E402
    BigMoveDay,
    PeriodWindow,
)


# ----------------------------------------------------------------------------
# Constants
# ----------------------------------------------------------------------------
# Service row set in the static external_request_config JSON tree — the
# runtime pacing source. Each code path maps to its own request_type row:
#   crawl    — scheduled download (www.zhihu.com search API, sleep_sec=90)
#   search   — one-off --question search (sleep_sec=2)
#   comments — per-item comments fetch (www.zhihu.com api/v4, sleep_sec=1.5,
#              browser-profile rotation OFF — stable UA)
SERVICE = "downloads.macro.zhihu.news"

# Endpoint URLs — the service's external_request_config JSON row (urls
# object) is the single source; a missing role raises at the point of use.
URLS = service_urls(SERVICE)

ZHIHU_SEARCH_URL = URLS["zhihu_search_url"]
DEFAULT_KEYWORD = "如何看待A股"
DEFAULT_COUNT = 10
DEFAULT_LOOKBACK = 5  # recent biz days force-refreshed each run
OUTPUT_DIR_NAME = "zhihu_news"
CACHED_MIN_BYTES = 80  # a valid stored JSON (even with 0 items) is a few hundred bytes
SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")
EDIT_TIME_TOLERANCE_DAYS = 3  # accept posts published within ±N days of target
# Question-mode query variety cap. The content API caps Count at 10 and has
# NO pagination (Offset/Page echo page 1 — probed 2026-11-27), so recall
# beyond one page comes from QUERY VARIETY: the question searches under its
# segmented keyword variants too and the pools merge (≤ one request each).
QUESTION_MAX_QUERIES = 3
# Scheduled crawl target kinds (each target = one ask = one artifact).
DAILY_KIND = "daily"
LATEST_KIND = "latest"
# The date-less "latest news" ask of every run (user-directed 2026-12-15):
# the foreign-house commentary (Morgan Stanley / Reuters / Bloomberg) the
# dated daily question never surfaces. The query embeds NO date, so its
# items are validated against a RECENCY window instead of a biz date — a
# parseable title date or EditTime must fall within the last
# LATEST_RECENT_DAYS calendar days of the run date, never past it
# (future_dated stays the fake-date rule). One ask per run,
# force-refreshed like the tmr/tday snapshots.
LATEST_QUERY = "大摩，路透社，彭博社最新消息"
LATEST_RECENT_DAYS = 7
# Historical (cache-skip) misses fetched per run at most — the rest defer to
# the next run. 0 = no cap. At the 90s crawl cadence the default keeps a
# newly added target family to ~1 hour a night.
DEFAULT_BACKFILL_CAP = 40

# Scheduled crawl cadence (request_type "crawl").
SLEEP_SEC = sleep_sec_for(SERVICE, "crawl")
# One-off question mode (--question): a single request, so the anti-bot
# cadence drops from the scheduled crawl row to the interactive "search"
# row so the UI can wait for it.
SEARCH_SLEEP_SEC = sleep_sec_for(SERVICE, "search")
# Comments fetch (--with-comments): per-item cadence against www.zhihu.com
# (public api/v4 root_comments — no Bearer auth), from the "comments" row.
COMMENT_SLEEP_SEC = sleep_sec_for(SERVICE, "comments")
COMMENT_PAGE_LIMIT = 20  # root comments per page (api max for one call)
COMMENT_PAGE_CAP = 3     # pages per item — bounds interactive latency
# Stdout marker prefixing the JSON result envelope. The logger stream also
# writes to stdout, so the API layer scans for the LAST marker line.
SEARCH_RESULT_MARKER = "@@NEWS_SEARCH_JSON@@"

logger = setup_logger("zhihu_news")


# ----------------------------------------------------------------------------
# Env / API key
# ----------------------------------------------------------------------------
def _load_env() -> None:
    """Load ZHIHU_API_KEY from the project-root ``.env`` if not already set."""
    env_path = _PROJECT_ROOT / ".env"
    if not env_path.exists():
        return
    with env_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            os.environ.setdefault(key.strip(), val.strip())


def get_api_key() -> str:
    _load_env()
    key = os.environ.get("ZHIHU_API_KEY", "").strip()
    if not key:
        # The root .env's keys migrated into static.secret_config
        # (2026-11-06, Config → Secrets tab) and the file was deleted —
        # fall back to the registry's web_search / zhihu credential.
        from llm_agents._core.secret_config import get_secret

        key = get_secret("zhihu", "web_search") or ""
    if not key:
        raise RuntimeError(
            "ZHIHU_API_KEY not found: set it in the environment or store the "
            "web_search / zhihu credential in static.secret_config "
            "(Config → Secrets tab)."
        )
    return key


# ----------------------------------------------------------------------------
# Date extraction from item titles
# ----------------------------------------------------------------------------
# Ordered patterns: Chinese long form first (matches the query style), then
# dash / dot / compact numeric forms.
_DATE_PATTERNS: List[re.Pattern] = [
    re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"),
    re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})"),
    re.compile(r"(\d{4})\.(\d{1,2})\.(\d{1,2})"),
    re.compile(r"(?<!\d)(\d{4})(\d{2})(\d{2})(?!\d)"),
]


def extract_date_from_title(title: str) -> Optional[date]:
    """Try to extract a date from *title*. Returns None if no date is found."""
    if not title:
        return None
    for pat in _DATE_PATTERNS:
        m = pat.search(title)
        if m:
            try:
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            except ValueError:
                continue
    return None


# ----------------------------------------------------------------------------
# Query / output path construction
# ----------------------------------------------------------------------------
def build_query(target: date) -> str:
    return f"如何看待{target.year}年{target.month}月{target.day}日A股市场行情？"


def build_output_path(out_dir: Path, keyword: str, target: date) -> Path:
    return out_dir / f"{keyword}_{target.strftime('%Y-%m-%d')}.json"


# ----------------------------------------------------------------------------
# Response validation
# ----------------------------------------------------------------------------
def _rejection_reason(d_item: Optional[date], target: date) -> Optional[str]:
    """Return a rejection reason string, or None if the item should be kept.

    Acceptance rule: keep only items whose title date *exactly* matches the
    target biz date. Items with no parseable date in the title are kept (we
    cannot validate them and prefer not to drop potentially-relevant content).

    The search keyword embeds a date, so the API frequently returns posts
    about the same month/day in an adjacent year (±1) or about a different
    day/month entirely — those are rejected with a classified reason.
    """
    if d_item is None:
        return None  # cannot validate -> keep
    if d_item == target:
        return None  # exact match -> accept
    # Year off by ±1 — the most common adjacent-year false positive
    if d_item.year == target.year - 1 or d_item.year == target.year + 1:
        return "year_off_by_one"
    if d_item.year != target.year:
        return "year_mismatch"
    # Same year from here on
    if d_item.month != target.month:
        return "month_mismatch"
    # Same year, same month, different day (covers yesterday & future days)
    return "day_mismatch"


def _edit_time_to_date(edit_time: Any) -> Optional[date]:
    """Convert an ``EditTime`` Unix-seconds timestamp to an Asia/Shanghai date."""
    if edit_time is None:
        return None
    try:
        ts = int(edit_time)
    except (TypeError, ValueError):
        return None
    if ts <= 0:
        return None
    try:
        return datetime.fromtimestamp(ts, tz=SHANGHAI_TZ).date()
    except (OverflowError, OSError, ValueError):
        return None


def _edit_time_rejection_reason(edit_date: Optional[date], target: date) -> Optional[str]:
    """Validate the item's publish/update (``EditTime``) date against *target*.

    Returns a rejection reason, or None to accept. The ``EditTime`` timestamp
    is the authoritative "when" of a post: a market commentary for the target
    biz date is normally published the day before (preview), on the day, or a
    few days after (delayed reflection) — so a ±``EDIT_TIME_TOLERANCE_DAYS``
    window is accepted within the same year. Posts from an adjacent year (±1)
    are rejected (the typical adjacent-year false positive returned by the
    date-embedded search keyword). Missing/invalid ``EditTime`` -> keep (the
    title-date check still applies).
    """
    if edit_date is None:
        return None  # cannot validate -> keep
    if edit_date.year == target.year - 1 or edit_date.year == target.year + 1:
        return "edit_time_year_off_by_one"
    if edit_date.year != target.year:
        return "edit_time_year_mismatch"
    if abs((edit_date - target).days) > EDIT_TIME_TOLERANCE_DAYS:
        return "edit_time_out_of_window"
    return None  # within tolerance, same year -> accept


def _future_rejection_reason(edit_date: Optional[date],
                             today: Optional[date]) -> Optional[str]:
    """``future_dated`` when the ``EditTime`` date lies AFTER *today*.

    No post is published in the future: a stamp past today is a fake date
    (scheduled / wrong), on every path — including the ``tmr_forcast``
    target, whose ±3-day window would otherwise reach past today.
    """
    if edit_date is None:
        return None  # cannot validate -> keep
    if today is None:
        today = date.today()
    return "future_dated" if edit_date > today else None


def validate_items(
    items: List[Dict[str, Any]],
    target: date,
    today: Optional[date] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, int], List[Dict[str, str]]]:
    """Filter *items* by title-date AND ``EditTime`` validation.

    An item is kept only if *both* checks pass: the title date must exactly
    match *target* (or carry no parseable date), and the ``EditTime`` publish
    date must fall within the same year and ±``EDIT_TIME_TOLERANCE_DAYS`` of
    *target*. This catches adjacent-year posts returned by the date-embedded
    search keyword even when the title omits a date. A publish date after
    *today* (default: the run date) is rejected as ``future_dated``.

    Returns (accepted_items, reason_counts, rejected_log) where each
    ``rejected_log`` entry records the title, the parsed title date, the raw
    ``EditTime``, the parsed edit date, and the rejection reason.
    """
    accepted: List[Dict[str, Any]] = []
    reason_counts: Dict[str, int] = {}
    rejected_log: List[Dict[str, str]] = []
    for it in items:
        title = it.get("Title", "") or ""
        edit_time = it.get("EditTime")
        d_item = extract_date_from_title(title)
        edit_date = _edit_time_to_date(edit_time)

        # Title-date check first (exact match required); then EditTime check.
        reason = _rejection_reason(d_item, target)
        if reason is None:
            reason = _edit_time_rejection_reason(edit_date, target)
        if reason is None:
            reason = _future_rejection_reason(edit_date, today)

        if reason is None:
            accepted.append(it)
        else:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
            rejected_log.append({
                "title": title,
                "title_date": d_item.strftime("%Y-%m-%d") if d_item else "",
                "edit_time": edit_time,
                "edit_date": edit_date.strftime("%Y-%m-%d") if edit_date else "",
                "reason": reason,
            })
    return accepted, reason_counts, rejected_log


def validate_window_items(
    items: List[Dict[str, Any]],
    window: PeriodWindow,
    today: Optional[date] = None,
) -> Tuple[List[Dict[str, Any]], Dict[str, int], List[Dict[str, str]]]:
    """Filter *items* by the weekly / monthly *window* they were asked about.

    The period asks name a whole week or month, so the daily exact-date rule
    does not apply. An item is kept when its title date (when it carries a
    parseable one) falls inside the window **and** its ``EditTime`` date
    falls inside the window extended by the kind's grace (weekly 1 day,
    monthly 5 — the reviews land just after the period closes), never
    past *today* (``future_dated``, the same fake-date rule as the daily
    path). A missing ``EditTime`` is kept (the title-date check still
    applies). Same return shape as :func:`validate_items`; rejections are
    ``title_date_out_of_period`` / ``edit_time_out_of_period`` /
    ``future_dated``.
    """
    today = today or date.today()
    latest = min(window.end + timedelta(days=window.grace_days), today)
    accepted: List[Dict[str, Any]] = []
    reason_counts: Dict[str, int] = {}
    rejected_log: List[Dict[str, str]] = []
    for it in items:
        title = it.get("Title", "") or ""
        edit_time = it.get("EditTime")
        d_item = extract_date_from_title(title)
        edit_date = _edit_time_to_date(edit_time)

        reason: Optional[str] = None
        if d_item is not None and not window.start <= d_item <= window.end:
            reason = "title_date_out_of_period"
        if reason is None and _future_rejection_reason(edit_date, today):
            reason = "future_dated"
        if (reason is None and edit_date is not None
                and not window.start <= edit_date <= latest):
            reason = "edit_time_out_of_period"

        if reason is None:
            accepted.append(it)
        else:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
            rejected_log.append({
                "title": title,
                "title_date": d_item.strftime("%Y-%m-%d") if d_item else "",
                "edit_time": edit_time,
                "edit_date": edit_date.strftime("%Y-%m-%d") if edit_date else "",
                "reason": reason,
            })
    return accepted, reason_counts, rejected_log


def validate_latest_items(
    items: List[Dict[str, Any]],
    today: date,
    recent_days: int = LATEST_RECENT_DAYS,
) -> Tuple[List[Dict[str, Any]], Dict[str, int], List[Dict[str, str]]]:
    """Filter the date-less latest-news ask's items by a RECENCY window.

    The ask (大摩，路透社，彭博社最新消息) embeds NO date, so the daily
    exact-date rule does not apply — a post discussing this week's reports
    carries any recent date or none. An item is kept when both its
    parseable title date (when it carries one) and its ``EditTime`` date
    fall within ``[today - recent_days, today]``; anything past *today* is
    the ``future_dated`` fake-date rule (same as every path), anything
    before the window is ``*_out_of_window`` — the API answers the query
    with old high-rank posts too, and those are not "latest". A missing
    ``EditTime`` is kept (the title-date check still applies). Same return
    shape as :func:`validate_items`.
    """
    start = today - timedelta(days=recent_days)
    accepted: List[Dict[str, Any]] = []
    reason_counts: Dict[str, int] = {}
    rejected_log: List[Dict[str, str]] = []
    for it in items:
        title = it.get("Title", "") or ""
        edit_time = it.get("EditTime")
        d_item = extract_date_from_title(title)
        edit_date = _edit_time_to_date(edit_time)

        reason: Optional[str] = None
        if d_item is not None and not start <= d_item <= today:
            reason = "title_date_out_of_window"
        if reason is None and _future_rejection_reason(edit_date, today):
            reason = "future_dated"
        if (reason is None and edit_date is not None
                and not start <= edit_date <= today):
            reason = "edit_time_out_of_window"

        if reason is None:
            accepted.append(it)
        else:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
            rejected_log.append({
                "title": title,
                "title_date": d_item.strftime("%Y-%m-%d") if d_item else "",
                "edit_time": edit_time,
                "edit_date": edit_date.strftime("%Y-%m-%d") if edit_date else "",
                "reason": reason,
            })
    return accepted, reason_counts, rejected_log


# ----------------------------------------------------------------------------
# Persistence
# ----------------------------------------------------------------------------
def save_response(
    out_path: Path,
    *,
    query: str,
    keyword: str,
    target: date,
    raw_data: Optional[Dict[str, Any]],
    accepted_items: List[Dict[str, Any]],
    rejection_reasons: Dict[str, int],
    rejected_log: List[Dict[str, str]],
    total_returned: int,
    author: Optional[str] = None,
    comments: Optional[List[Dict[str, Any]]] = None,
    query_variants: Optional[List[Dict[str, Any]]] = None,
    period: Optional[Dict[str, Any]] = None,
) -> None:
    """Write the filtered response + filter metadata to *out_path*.

    *author* records the optional author filter of a one-off question search
    (always None for the scheduled downloads). *comments* carries the
    ``--with-comments`` fetch (list of {content_id, comments}); it is stored
    under the artifact's top-level ``comments`` key so builds.text can load
    them into text.news_comments. *query_variants* carries the per-query
    rows of a multi-variant question search ({query, returned, ok}) — the
    item pool then spans several API calls, so ``code``/``search_hash_id``
    stay unset (they belong to one response) and the variants are the audit.
    *period* (``PeriodWindow.to_dict()``) marks a weekly / monthly artifact
    with the window its items were validated against; daily and big-move
    artifacts leave it None.
    """
    data_obj: Dict[str, Any] = raw_data.get("Data") if raw_data else None
    if not isinstance(data_obj, dict):
        data_obj = {}
    payload = {
        "query": query,
        "keyword": keyword,
        "target_date": target.strftime("%Y-%m-%d"),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "code": raw_data.get("Code") if raw_data else None,
        "message": raw_data.get("Message") if raw_data else None,
        "search_hash_id": data_obj.get("SearchHashId"),
        "has_more": data_obj.get("HasMore"),
        "empty_reason": data_obj.get("EmptyReason"),
        "items": accepted_items,
        "comments": comments or [],
        "period": period,
        "filter_stats": {
            "author_filter": author,
            "total_returned": total_returned,
            "accepted": len(accepted_items),
            "rejected": total_returned - len(accepted_items),
            "rejection_reasons": rejection_reasons,
            "rejected_log": rejected_log,
            "query_variants": query_variants or [],
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)


def is_cached(out_path: Path) -> bool:
    """Return True if *out_path* exists and looks like a valid stored response."""
    if not out_path.exists() or not out_path.is_file():
        return False
    try:
        if out_path.stat().st_size < CACHED_MIN_BYTES:
            return False
    except OSError:
        return False
    try:
        with out_path.open("r", encoding="utf-8") as f:
            obj = json.load(f)
    except (ValueError, OSError):
        return False
    return isinstance(obj, dict) and "target_date" in obj


# ----------------------------------------------------------------------------
# Filename / author normalizers (one-off question search helpers)
# ----------------------------------------------------------------------------
def _sanitize_filename_part(s: str, max_len: int = 40) -> str:
    """Strip filesystem-unsafe ASCII chars + whitespace for a readable name.

    Full-width CJK punctuation (，？：etc.) is filename-safe and kept, so a
    Chinese question stays readable in the artifact name.
    """
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "", s)
    return cleaned[:max_len] or "search"


def _clean_author(v: Any) -> str:
    """Trim whitespace/invisible separators — same rule as builds.text."""
    if not v:
        return ""
    v = re.sub(r"[\u200b\u200c\u200d\ufeff\u200e\u200f]", "", str(v)).strip()
    return v


# Interrogative scaffolding that opens every question (如何看待…？) but
# carries no query meaning — dropped from the keyword variants.
_QUESTION_SCAFFOLDING = frozenset({
    "如何", "看待", "怎么", "怎样", "什么", "为何", "为啥",
    "请问", "评价", "谈谈", "聊聊", "看看", "说说", "你们", "大家",
})


def _content_words(words: List[str]) -> List[str]:
    """Segmented words that carry query meaning — drop pure punctuation,
    1-char function words (的/了/？) and the 如何看待-style scaffolding:
    they only dilute the keyword variant."""
    out: List[str] = []
    for w in words:
        w = w.strip()
        if w in _QUESTION_SCAFFOLDING:
            continue
        if len(w) >= 2 and re.search(r"[\u4e00-\u9fffA-Za-z0-9]", w):
            out.append(w)
    return out


def build_question_variants(
    question: str, max_queries: int = QUESTION_MAX_QUERIES,
) -> List[str]:
    """Query variants for one question — the raw text + segmented keyword
    forms, deduped, capped at *max_queries*.

    The content API answers ONE query with at most ``Count`` (≤10) items and
    cannot paginate, so recall comes from re-querying the same question in
    different shapes: the raw question keeps the canonical answer set, the
    space-joined content-word forms (StructBERT segmentation, host-first
    with the in-process fallback) recall what the 如何看待…？ scaffolding
    crowds out of the first page. Degradation is total: a segmentation
    failure (or no content words, or every variant colliding) leaves just
    the raw question.
    """
    variants = [question]
    try:
        from _common.tokenization import ChineseWordSegmenter

        words = ChineseWordSegmenter.get().segment(question)
    except Exception as e:  # noqa: BLE001 — segmenter down must not kill the search
        logger.warning("  segmentation failed (%s: %s) — raw question only",
                       type(e).__name__, e)
        return variants
    content = _content_words(words)
    if len(content) >= 2:
        variants.append(" ".join(content))
    if len(content) > 2:
        variants.append(" ".join(content[:2]))
    deduped: List[str] = []
    for v in variants:
        if v.strip() and v not in deduped:
            deduped.append(v)
        if len(deduped) >= max_queries:
            break
    return deduped


def _item_dedup_key(it: Dict[str, Any]) -> str:
    """Cross-query identity of a raw search item — ContentID first, else the
    URL's path (the utm_* query params vary per capture), else the title.
    Mirrors the corpus loader's dedup key (builds.text.loaders.zhihu)."""
    cid = str(
        it.get("ContentID") if it.get("ContentID") is not None else ""
    ).strip()
    if cid:
        return f"id:{cid}"
    url = (it.get("Url") or "").strip()
    if url:
        return f"url:{url.split('?', 1)[0]}"
    return f"title:{(it.get('Title') or '').strip()}"


def _item_is_fresher(dup: Dict[str, Any], keep: Dict[str, Any]) -> bool:
    """True when *dup*'s EditTime is strictly newer than *keep*'s — a later
    copy of the same answer wins field-by-field only then (the loader's
    ``_merge_answer_copy`` rule, on the raw items)."""
    try:
        dup_ts = int(dup.get("EditTime"))
    except (TypeError, ValueError):
        return False
    try:
        keep_ts = int(keep.get("EditTime"))
    except (TypeError, ValueError):
        return True
    return dup_ts > keep_ts


# ----------------------------------------------------------------------------
# Comments (--with-comments): public www.zhihu.com api/v4 root_comments.
#
# The official developer platform exposes no comments endpoint (probed), so
# comments come from the site's public api: /api/v4/answers/{id}/root_comments
# for Answer items, /api/v4/articles/{id}/root_comments for Article items —
# the ids are the tails of the item's Url. Root comments arrive with their
# first-level replies embedded in child_comments; both are flattened into
# rows. No auth: plain browser-profile headers via the shared anti-bot proxy.
# ----------------------------------------------------------------------------
_COMMENT_API = URLS["comment_api"]

_ANSWER_ID_RE = re.compile(r"/answer/(\d+)")
_ARTICLE_ID_RE = re.compile(r"/p/(\d+)")

# Plain browser headers — proven to work on the public root_comments API (the
# anti-bot browser-profile rotation + random query param trips a 403 there,
# so this fetch deliberately bypasses the proxy's request path).
_COMMENT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": "https://www.zhihu.com/",
}


def _content_ref(url: str) -> Optional[Tuple[str, str]]:
    """(kind, id) from an item Url, or None: ('answer', id) | ('article', id)."""
    if not url:
        return None
    m = _ANSWER_ID_RE.search(url)
    if m:
        return ("answers", m.group(1))
    m = _ARTICLE_ID_RE.search(url)
    if m:
        return ("articles", m.group(1))
    return None


def _comment_rows(raw_comments: List[Dict[str, Any]], root_id: Optional[int] = None) -> List[Dict[str, Any]]:
    """Flatten one root_comments page into threaded rows.

    *root_id* is None for root comments; embedded replies carry their root's
    comment id as ``parent_comment_id`` so the load/UI side can rebuild the
    thread. votes = the comment like count (vote_count), NULL when absent.
    """
    rows: List[Dict[str, Any]] = []
    for c in raw_comments or []:
        if not isinstance(c, dict) or c.get("is_delete"):
            continue
        try:
            cid = int(c.get("id"))
        except (TypeError, ValueError):
            continue
        created = c.get("created_time")
        try:
            created_date = (
                datetime.fromtimestamp(int(created), tz=SHANGHAI_TZ).date().isoformat()
                if created else None
            )
        except (TypeError, ValueError, OSError, OverflowError):
            created_date = None
        try:
            votes = int(c.get("vote_count"))
        except (TypeError, ValueError):
            votes = None
        member = (c.get("author") or {}).get("member") or {}
        rows.append({
            "comment_id": cid,
            "parent_comment_id": root_id,
            "author": _clean_author(member.get("name")) or None,
            "content": (c.get("content") or "").strip() or None,
            "date": created_date,
            "votes": votes,
            "is_reply": root_id is not None,
        })
        if root_id is None and c.get("child_comments"):
            rows.extend(_comment_rows(c["child_comments"], root_id=cid))
    return rows


class ZhihuCommentsFetcher:
    """Per-item comments fetch (--with-comments) — the former
    ``fetch_item_comments`` / ``with_comments_for_items`` functions as
    methods with unchanged bodies."""

    def fetch_item_comments(
        self,
        session: requests.Session,
        url: str,
        *,
        sleep_sec: Optional[float] = None,
        proxy: Optional[AntiBotProxy] = None,
    ) -> List[Dict[str, Any]]:
        """Fetch all root comments (± replies) for one item Url. [] on any failure.

        Through the service's external_request_config ``comments`` row (rotation
        OFF, random param OFF, short sleep — rotation and the random query param
        both trip a 403 on the public root_comments API) — with fixed browser
        headers (see _COMMENT_HEADERS), no Bearer auth — while still getting
        audit coverage and the jittered post-success pacing sleep.
        """
        ref = _content_ref(url or "")
        if ref is None:
            return []
        if sleep_sec is None:
            sleep_sec = COMMENT_SLEEP_SEC
        if proxy is None:
            proxy = AntiBotProxy(service=SERVICE, request_type="comments")
        kind, cid = ref
        rows: List[Dict[str, Any]] = []
        offset = 0
        for _page in range(COMMENT_PAGE_CAP):
            api = (
                f"{_COMMENT_API}/{kind}/{cid}/root_comments"
                f"?limit={COMMENT_PAGE_LIMIT}&offset={offset}&order=normal&status=open"
            )
            resp = proxy.get(
                session, api, headers=_COMMENT_HEADERS,
                sleep_sec=sleep_sec,
                logger=logger, log_tag="  [comments] ",
            )
            if resp is None:
                logger.warning("  comments request failed %s/%s", kind, cid)
                return rows
            try:
                data = resp.json()
            except ValueError:
                logger.warning("  comments JSON parse error: %s/%s", kind, cid)
                return rows
            page_items = data.get("data") or []
            rows.extend(_comment_rows(page_items))
            paging = data.get("paging") or {}
            if paging.get("is_end") or not page_items:
                break
            offset += COMMENT_PAGE_LIMIT
        return rows

    def with_comments_for_items(
        self,
        items: List[Dict[str, Any]],
        *,
        sleep_sec: Optional[float] = None,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """Fetch comments for every *items* entry that reports CommentCount > 0.

        Returns {ContentID: [comment rows]} (PK-deduped per item — the same
        comment id can never appear twice within one item). Items without a
        parseable content ref or with zero comments are absent from the result.
        *sleep_sec* defaults to the service's external_request_config JSON
        ``comments`` row.
        """
        if sleep_sec is None:
            sleep_sec = COMMENT_SLEEP_SEC
        session = requests.Session()
        out: Dict[str, List[Dict[str, Any]]] = {}
        fetched = skipped = 0
        for it in items:
            cid = (it.get("ContentID") or "").strip()
            try:
                n_comments = int(it.get("CommentCount") or 0)
            except (TypeError, ValueError):
                n_comments = 0
            if not cid or n_comments <= 0:
                skipped += 1
                continue
            rows = self.fetch_item_comments(session, it.get("Url") or "", sleep_sec=sleep_sec)
            # PK dedupe within the item: the flat list may repeat an id when the
            # API returns overlapping pages — a batch with duplicate PKs would
            # make the build's upsert raise "cannot affect row a second time".
            deduped: Dict[int, Dict[str, Any]] = {}
            for row in rows:
                deduped.setdefault(row["comment_id"], row)
            out[cid] = list(deduped.values())
            fetched += 1
            logger.info("  comments %s: %d row(s) (api count=%s)",
                        cid, len(out[cid]), n_comments)
            time.sleep(random.uniform(sleep_sec * 0.8, sleep_sec * 1.2))
        if fetched or skipped:
            logger.info("  comments fetched for %d item(s), skipped %d without comments",
                        fetched, skipped)
        return out


def fetch_item_comments(
    session: requests.Session,
    url: str,
    *,
    sleep_sec: Optional[float] = None,
    proxy: Optional[AntiBotProxy] = None,
) -> List[Dict[str, Any]]:
    """Module-level shim over :meth:`ZhihuCommentsFetcher.fetch_item_comments`
    — exact signature, the import surface ``builds.text.backfill_comments``
    uses."""
    return ZhihuCommentsFetcher().fetch_item_comments(
        session, url, sleep_sec=sleep_sec, proxy=proxy)


# ----------------------------------------------------------------------------
# Main download orchestrator
# ----------------------------------------------------------------------------
def _last_n_biz_days_before(ref: date, n: int) -> List[date]:
    """Return the *n* most recent trading days strictly before *ref*, newest-first.

    Holidays and weekends are skipped via ``is_trading_day``.
    """
    out: List[date] = []
    if n <= 0:
        return out
    cursor = ref - timedelta(days=1)
    while len(out) < n:
        if is_trading_day(cursor):
            out.append(cursor)
        cursor -= timedelta(days=1)
    return out


class ZhihuNewsDownload(DownloadJob):
    """DownloadJob for the Zhihu news downloader — the former ``main()``
    body is ``run()`` verbatim (argparse moved to ``add_arguments`` /
    ``apply_args``), and the download / one-off-question / API-call
    functions became methods with unchanged bodies; the pure parsers,
    constants and persistence helpers stay module-level."""

    description = "Download Zhihu search results for A-share biz dates"
    component = "zhihu_news"

    def __init__(self) -> None:
        super().__init__()
        self.comments_fetcher = ZhihuCommentsFetcher()

    # ------------------------------------------------------------------
    # API call
    # ------------------------------------------------------------------
    def search_zhihu(
        self,
        session: requests.Session,
        proxy: AntiBotProxy,
        query: str,
        api_key: str,
        *,
        count: int = DEFAULT_COUNT,
        max_retries: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        """Call the Zhihu search API via the shared anti-bot proxy.

        Returns the parsed JSON dict or None. Retries on transient rate-limiting
        (API ``Code=30001``) or network failures with exponential backoff
        (max_retries / backoff base from the service's external_request_config
        JSON ``search`` row, former inline constants as fallback). The proxy
        handles browser-fingerprint rotation, the ``random`` query param,
        host-blocking detection, and the inter-request sleep cadence; the Bearer
        credential is injected by the proxy's ``api_key`` support and the
        request-scoped timestamp header travels in *headers*.
        """
        headers = {
            "X-Request-Timestamp": str(int(time.time())),
            "Content-Type": "application/json",
        }
        params = {"Query": query, "Count": count}

        # Retry policy from the service's external_request_config JSON row
        # (search: max_retries=3, retry_backoff_sec=1); the former inline
        # constants apply when the row omits them.
        row_max_retries, row_backoff_sec = retry_policy_for(SERVICE, "search")
        if max_retries is None:
            max_retries = row_max_retries if row_max_retries is not None else 3
        backoff_sec: float = row_backoff_sec if row_backoff_sec is not None else 1.0

        for attempt in range(1, max_retries + 1):
            if proxy.is_blocked(ZHIHU_SEARCH_URL):
                logger.error("  host blocked, aborting: %s", query)
                return None
            resp = proxy.get(
                session, ZHIHU_SEARCH_URL,
                params=params, headers=headers,
                api_key=api_key,
                logger=logger, log_tag="  ",
            )
            if resp is None:
                logger.warning("  request failed (attempt %d/%d)", attempt, max_retries)
                time.sleep(min(backoff_sec * 2 ** attempt, 30))
                continue

            try:
                data = resp.json()
            except ValueError as e:
                logger.error("  JSON parse error: %s (body: %s)", e, resp.text[:200])
                return None

            code = data.get("Code")
            if code == 0:
                return data
            if code == 30001:  # frequency limit — retry with backoff
                wait = min(2 ** attempt * 5, 60)
                logger.warning("  API rate limit (Code=30001), backing off %ds", wait)
                time.sleep(wait)
                continue
            # Non-retryable API error (10001 param, 20001 auth, 90001 internal)
            logger.error("  API error Code=%s Message=%s", code, data.get("Message"))
            return data

        logger.error("  exhausted retries for query: %s", query)
        return None

    # ------------------------------------------------------------------
    # One-off question search (UI question bar -> API route -> this method)
    # ------------------------------------------------------------------
    def search_zhihu_question(
        self,
        question: str,
        api_key: str,
        *,
        author: Optional[str] = None,
        count: int = DEFAULT_COUNT,
        sleep_sec: Optional[float] = None,
        out_dir: Optional[Path] = None,
        with_comments: bool = True,
    ) -> Dict[str, Any]:
        """Search the Zhihu content API for an arbitrary user *question*.

        Same request format as the scheduled download (GET ``zhihu_search`` with
        ``Query``/``Count`` + Bearer auth), but the query is the raw question
        text: items are NOT date-validated against an embedded date (there is
        none) and an optional *author* narrows the results to one
        ``AuthorName`` (case-insensitive exact match). The pooled result is
        stored in the shared artifact dir as
        ``search_<question>_<md5>_<today>.json`` so the next ``builds.text``
        run ingests it, and the parsed result is echoed on stdout as a
        marker-prefixed JSON envelope for the API layer.

        Recall + cleanup pipeline (the API caps Count at 10 and cannot
        paginate):

          1. the question searches under its segmented VARIANTS
             (:func:`build_question_variants` — raw text + content-word
             forms, one ≤10-item request each);
          2. future-dated items (EditTime after today, Asia/Shanghai) drop
             as FAKE DATES — a scheduled/wrong stamp would otherwise ride
             into the artifact and, via the loader, into the dated corpus
             (the loader keeps a matching guard);
          3. the pooled items dedupe by ContentID/URL path — a copy is
             merged only when its EditTime is strictly fresher
             (:func:`_item_is_fresher`).

        *sleep_sec* defaults to the service's external_request_config JSON
        ``search`` row; an explicit value overrides only that base sleep.

        Returns the envelope dict (also what gets printed).
        """
        if out_dir is None:
            out_dir = resolve_out_dir(str(Path(__file__).resolve()), OUTPUT_DIR_NAME)

        if sleep_sec is None:
            sleep_sec = SEARCH_SLEEP_SEC
        session = requests.Session()
        proxy = AntiBotProxy(replace(
            antibot_config_for(SERVICE, "search"), base_sleep_sec=sleep_sec,
        ))

        queries = build_question_variants(question)
        logger.info("question search: %s (author=%s count=%d, %d variant query/queries)",
                    question, author or "-", count, len(queries))

        # 1+2+3. One pooled pass over every variant query: future-dated items
        # drop at ingest into the pool; repeats merge on the fresher EditTime.
        today = datetime.now(tz=SHANGHAI_TZ).date()
        pooled: Dict[str, Dict[str, Any]] = {}
        total_returned = 0
        dropped_future = 0
        per_query: List[Dict[str, Any]] = []
        rejected_log: List[Dict[str, str]] = []
        any_ok = False
        for q in queries:
            raw = self.search_zhihu(session, proxy, q, api_key, count=count)
            ok = raw is not None and raw.get("Code") == 0
            any_ok = any_ok or ok
            items = ((raw or {}).get("Data") or {}).get("Items") or []
            total_returned += len(items)
            per_query.append({"query": q, "returned": len(items), "ok": ok})
            logger.info("  [%s] returned=%d ok=%s", q, len(items), ok)
            for it in items:
                if not isinstance(it, dict):
                    continue
                edit_date = _edit_time_to_date(it.get("EditTime"))
                if edit_date is not None and edit_date > today:
                    dropped_future += 1
                    rejected_log.append({
                        "title": (it.get("Title") or "")[:200],
                        "title_date": "",
                        "edit_time": it.get("EditTime"),
                        "edit_date": edit_date.strftime("%Y-%m-%d"),
                        "reason": "future_dated",
                    })
                    continue
                key = _item_dedup_key(it)
                first = pooled.get(key)
                if first is not None:
                    if _item_is_fresher(it, first):
                        pooled[key] = it
                    continue
                pooled[key] = it
        kept = list(pooled.values())
        logger.info("  pooled=%d returned=%d across %d query(ies) dropped_future=%d",
                    len(kept), total_returned, len(queries), dropped_future)

        if author:
            author_clean = _clean_author(author)
            kept = [
                it for it in kept
                if (_clean_author(it.get("AuthorName")) or "").casefold()
                == author_clean.casefold()
            ]
        logger.info("  kept=%d (author=%s) ok=%s",
                    len(kept), author or "-", any_ok)

        comments: List[Dict[str, Any]] = []
        if with_comments and any_ok and kept:
            comments_by_cid = self.comments_fetcher.with_comments_for_items(kept, sleep_sec=COMMENT_SLEEP_SEC)
            comments = [
                {"content_id": cid, "comments": rows}
                for cid, rows in comments_by_cid.items()
            ]

        # Persist with the shared schema (target_date = fetch date; items carry
        # their own EditTime publish dates, which is what the loader dates by).
        # raw_data stays unset: the pool spans several responses, so the
        # single-response fields (code/hash/has_more) have no owner — the
        # per-query rows in filter_stats are the audit instead.
        target = date.today()
        digest = hashlib.md5(question.encode("utf-8")).hexdigest()[:8]
        out_path = out_dir / (
            f"search_{_sanitize_filename_part(question)}_{digest}_"
            f"{target.strftime('%Y-%m-%d')}.json"
        )
        save_response(
            out_path,
            query=question,
            keyword=question,
            target=target,
            raw_data=None,
            accepted_items=kept,
            rejection_reasons={"future_dated": dropped_future} if dropped_future else {},
            rejected_log=rejected_log,
            total_returned=total_returned,
            author=author,
            comments=comments,
            query_variants=per_query,
        )
        logger.info("  saved %s (comments=%d)", out_path.name,
                    sum(len(c["comments"]) for c in comments))

        envelope = {
            "success": bool(any_ok),
            "question": question,
            "source": "zhihu",
            "author": author,
            "total_returned": total_returned,
            "returned": len(kept),
            "dropped_future": dropped_future,
            "queries": [row["query"] for row in per_query],
            "per_query": per_query,
            "comments": sum(len(c["comments"]) for c in comments),
            "out_file": str(out_path),
            "items": kept,
        }
        print(
            SEARCH_RESULT_MARKER + json.dumps(envelope, ensure_ascii=False),
            flush=True,
        )
        return envelope

    # ------------------------------------------------------------------
    # Main download orchestrator
    # ------------------------------------------------------------------
    def _build_targets(
        self,
        *,
        out_dir: Path,
        keyword: str,
        start: date,
        lookback: int,
        today: date,
        big_move_days: Sequence[BigMoveDay],
        with_weekly: bool,
        with_monthly: bool,
        big_mv_pct: float,
        with_latest: bool = True,
    ) -> List[Dict[str, Any]]:
        """Build the ordered (newest-first) list of download targets.

        Each target is ONE ask = ONE artifact:
        ``{"date": date, "path": Path, "force": bool, "kind": str,
        "query": str, "window": Optional[PeriodWindow]}`` where ``date`` is
        the biz date the ask names (for a weekly / monthly ask: the window's
        anchor, for the latest-news ask: the run date), ``kind`` the target
        family (``daily`` / ``latest`` / ``bigmv`` / ``weekly`` /
        ``monthly``) and ``window`` the period the items are validated
        against (None for the dated + latest asks). Holidays/weekends are
        skipped via ``_common._holidays_and_weekdays``.

        Targets (in execution order):
          1. **Tomorrow** — the next trading day strictly after today. The query
             asks about tomorrow's market; saved to ``<keyword>_tmr_forcast_<today>.json``
             and re-fetched every run.
          2. **Today** — only if today is a trading day. Saved to
             ``<keyword>_tday_snapshot_<today>.json`` and re-fetched every run.
          3. **The latest-news ask** — the date-less ``LATEST_QUERY``, one per
             run; saved to ``<keyword>_latest_<today>.json`` and re-fetched
             every run (its items carry their own recent dates — see
             ``validate_latest_items``).
          4. **Last ``lookback`` biz days before today** — saved to
             ``<keyword>_<biz-date>.json`` and force-refreshed (overwritten) every
             run so recent commentary picks up late-arriving posts.
          5. **Older biz dates** from ``start`` (default 2020-01-01) up to the
             day before the lookback window — saved to ``<keyword>_<biz-date>.json``
             and skipped when a valid cached file exists.
          6. **Big-drop / big-rise days** (*big_move_days*, already observed
             by the caller) — the extra cause / reaction / sector / driver /
             outlook asks of ``big_moves``, newest first: the lookback dates
             force-refresh, older ones cache-skip.
          7. **Weekly** then **monthly** windows back to ``start`` — the
             review asks of ``periods``, newest first (``periods.py``).
        """
        today_str = today.strftime("%Y-%m-%d")
        targets: List[Dict[str, Any]] = []

        def dated(d: date, path: Path, is_forced: bool) -> Dict[str, Any]:
            return {"date": d, "path": path, "force": is_forced,
                    "kind": DAILY_KIND, "query": build_query(d),
                    "window": None}

        # 1. Tomorrow (next trading day strictly after today)
        tmr = next_business_day(today + timedelta(days=1))
        targets.append(dated(
            tmr, out_dir / f"{keyword}_tmr_forcast_{today_str}.json", True))

        # 2. Today (only if a trading day)
        if is_trading_day(today):
            targets.append(dated(
                today, out_dir / f"{keyword}_tday_snapshot_{today_str}.json",
                True))

        # 3. The date-less latest-news ask — one per run, force-refreshed
        if with_latest:
            targets.append({
                "date": today,
                "path": out_dir / f"{keyword}_latest_{today_str}.json",
                "force": True, "kind": LATEST_KIND, "query": LATEST_QUERY,
                "window": None,
            })

        # 4. Last `lookback` biz days strictly before today (force-refresh)
        recent = _last_n_biz_days_before(today, lookback)
        for d in recent:
            targets.append(dated(
                d, build_output_path(out_dir, keyword, d), True))

        # 5. Older biz dates (cache-skip): start .. day before the lookback window
        older_end = (recent[-1] if recent else today) - timedelta(days=1)
        if older_end >= start:
            for d in business_days(start, older_end, reverse=True):
                targets.append(dated(
                    d, build_output_path(out_dir, keyword, d), False))

        # 6. Big-drop / big-rise days: the lookback dates keep refreshing
        targets += big_moves.BigMoveTargets().build(
            big_move_days, out_dir=out_dir, keyword=keyword, start=start,
            today=today,
            forced_dates=[t["date"] for t in targets if t["force"]],
            min_pct=big_mv_pct)

        # 7. Weekly + monthly review windows
        planner = periods.PeriodPlanner()
        for kind, enabled in ((periods.WEEKLY, with_weekly),
                              (periods.MONTHLY, with_monthly)):
            if enabled:
                targets += planner.build(
                    kind, out_dir=out_dir, keyword=keyword,
                    start_floor=start, today=today)

        return targets

    def _observe_big_moves(
        self, start: date, today: date, *, code: str, min_pct: float,
    ) -> List[BigMoveDay]:
        """The big-drop / big-rise days in ``[start, today]`` — [] on failure.

        The extra asks are an add-on: a failed observation (DB unreachable,
        missing sql view) is logged and the crawl runs its dated targets
        alone — it must never kill the nightly chain.
        """
        try:
            days = big_moves.BigMoveObserver(
                code=code, min_pct=min_pct).observe(start, today)
        except Exception as e:  # noqa: BLE001 — fail-soft by contract
            logger.warning("  big-move observation FAILED (%s: %s) — "
                           "running without big-move asks",
                           type(e).__name__, e)
            return []
        if days:
            logger.info("  big-move days observed: %d (|chg| >= %g%%, %s) "
                        "since %s — latest %s %+.2f%%", len(days), min_pct,
                        code, start, days[0].date, days[0].change_pct)
        return days

    def download_zhihu_news(
        self,
        *,
        out_root: Optional[str] = None,
        start_date: Optional[str] = None,
        lookback: int = DEFAULT_LOOKBACK,
        keyword: str = DEFAULT_KEYWORD,
        count: int = DEFAULT_COUNT,
        sleep_sec: Optional[float] = None,
        force: bool = False,
        with_comments: bool = True,
        with_big_mv: bool = True,
        big_mv_pct: float = big_moves.BIG_MV_CHANGE_PCT,
        big_mv_code: str = big_moves.BIG_MV_INDEX,
        with_weekly: bool = True,
        with_monthly: bool = True,
        with_latest: bool = True,
        backfill_cap: int = DEFAULT_BACKFILL_CAP,
    ) -> Dict[str, Any]:
        out_dir = resolve_out_dir(str(Path(__file__).resolve()), OUTPUT_DIR_NAME, out_root)
        api_key = get_api_key()
        today = date.today()
        start = datetime.strptime(
            start_date or DEFAULT_START_DATE, "%Y-%m-%d").date()
        big_move_days: List[BigMoveDay] = []
        if with_big_mv and big_mv_pct > 0:
            big_move_days = self._observe_big_moves(
                start, today, code=big_mv_code, min_pct=big_mv_pct)
        targets = self._build_targets(
            out_dir=out_dir, keyword=keyword, start=start, lookback=lookback,
            today=today, big_move_days=big_move_days,
            with_weekly=with_weekly, with_monthly=with_monthly,
            big_mv_pct=big_mv_pct, with_latest=with_latest,
        )

        logger.info(
            "Zhihu news download: %d target(s) [%s .. %s] lookback=%d -> %s",
            len(targets),
            targets[0]["date"] if targets else "-",
            targets[-1]["date"] if targets else "-",
            lookback,
            out_dir,
        )

        # Pacing from the service's external_request_config JSON ``crawl`` row
        # (sleep_sec, jitter, timeouts, toggles); an explicit sleep_sec overrides
        # the row's base sleep only.
        if sleep_sec is None:
            sleep_sec = SLEEP_SEC
        session = requests.Session()
        proxy = AntiBotProxy(replace(
            antibot_config_for(SERVICE, "crawl"), base_sleep_sec=sleep_sec,
        ))
        downloaded = skipped_cached = failed = 0
        accepted_total = rejected_total = 0
        # Historical (cache-skip) misses fetched so far — the backfill cap's
        # counter; targets past the cap defer to the next run.
        backfill_fetched = deferred = 0
        # Cached skips are buffered silently and summarized as a single count
        # before the next real download, instead of one log line per skip — keeps
        # long backfill runs readable while still showing progress between real
        # downloads.
        cached_since_last_real = 0
        try:
            for i, t in enumerate(targets, 1):
                if proxy.is_blocked(ZHIHU_SEARCH_URL):
                    logger.warning("  host blocked — stopping download loop")
                    break

                target_date = t["date"]
                out_path = t["path"]
                force_this = t["force"] or force
                if not force_this and is_cached(out_path):
                    skipped_cached += 1
                    cached_since_last_real += 1
                    continue
                if not force_this and backfill_cap and backfill_fetched >= backfill_cap:
                    deferred += 1
                    continue

                # About to perform a real download — flush any buffered cached
                # skips so the user sees what was skipped between this and the
                # previous real download.
                if cached_since_last_real > 0:
                    logger.info(
                        "[%d/%d] %d cached file(s) skipped since last download",
                        i, len(targets), cached_since_last_real,
                    )
                    cached_since_last_real = 0

                query = t["query"]
                window = t["window"]
                logger.info("[%d/%d] %s %s query=%s", i, len(targets),
                            target_date, t["kind"], query)
                if not force_this:
                    backfill_fetched += 1

                raw = self.search_zhihu(session, proxy, query, api_key, count=count)
                period = window.to_dict() if window is not None else None
                if raw is None:
                    failed += 1
                    # API call rejected/failed — log an empty JSON with the
                    # required filename so is_cached can skip this target on
                    # future runs (compatible with the cache-skip backfill).
                    save_response(
                        out_path,
                        query=query,
                        keyword=keyword,
                        target=target_date,
                        raw_data=None,
                        accepted_items=[],
                        rejection_reasons={},
                        rejected_log=[],
                        total_returned=0,
                        period=period,
                    )
                    logger.info("  saved empty %s (API rejected)", out_path.name)
                    # search_zhihu already backed off during retries; ensure a
                    # cadence sleep before the next target on hard failure.
                    proxy.sleep()
                    continue

                data_obj = raw.get("Data") or {}
                items = data_obj.get("Items") or []
                total_returned = len(items)

                # Dated asks (daily + big-move) validate against their date;
                # period asks against their weekly / monthly window; the
                # latest-news ask against its recency window ending today.
                if t["kind"] == LATEST_KIND:
                    accepted, reasons, rejected_log = validate_latest_items(
                        items, today)
                elif window is None:
                    accepted, reasons, rejected_log = validate_items(
                        items, target_date, today)
                else:
                    accepted, reasons, rejected_log = validate_window_items(
                        items, window, today)
                accepted_total += len(accepted)
                rejected_total += total_returned - len(accepted)

                comments: List[Dict[str, Any]] = []
                if with_comments and accepted:
                    comments_by_cid = self.comments_fetcher.with_comments_for_items(accepted)
                    comments = [
                        {"content_id": cid, "comments": rows}
                        for cid, rows in comments_by_cid.items()
                    ]

                save_response(
                    out_path,
                    query=query,
                    keyword=keyword,
                    target=target_date,
                    raw_data=raw,
                    accepted_items=accepted,
                    rejection_reasons=reasons,
                    rejected_log=rejected_log,
                    total_returned=total_returned,
                    comments=comments,
                    period=period,
                )
                downloaded += 1
                logger.info(
                    "  saved %s (returned=%d accepted=%d rejected=%s)",
                    out_path.name, total_returned, len(accepted),
                    {k: v for k, v in reasons.items()} if reasons else "{}",
                )
                # Inter-request cadence is handled by proxy.get()'s auto-sleep.
        except KeyboardInterrupt:
            logger.warning("Interrupted by user")
        if deferred:
            logger.info("  backfill cap: %d historical target(s) not fetched "
                        "this run (--backfill-cap %d) — they retry next run",
                        deferred, backfill_cap)

        summary = {
            "downloaded": downloaded,
            "skipped_cached": skipped_cached,
            "failed": failed,
            "accepted_total": accepted_total,
            "rejected_total": rejected_total,
            "big_mv_days": len(big_move_days),
            "deferred": deferred,
            "out_dir": str(out_dir),
            "targets": len(targets),
        }
        logger.info(
            "Done. downloaded=%d skipped=%d failed=%d accepted=%d rejected=%d "
            "deferred=%d",
            downloaded, skipped_cached, failed, accepted_total, rejected_total,
            deferred,
        )
        return summary

    # ------------------------------------------------------------------
    # CLI hooks (DownloadJob)
    # ------------------------------------------------------------------
    def add_arguments(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--start-date", type=str, default=None,
                            help=f"Floor for older (cache-skip) biz dates YYYY-MM-DD. Default: {DEFAULT_START_DATE}")
        parser.add_argument("--lookback", type=int, default=DEFAULT_LOOKBACK,
                            help=f"Force-refresh the last N biz days before today. Default: {DEFAULT_LOOKBACK}")
        parser.add_argument("--keyword", type=str, default=DEFAULT_KEYWORD,
                            help=f"Keyword / filename prefix. Default: {DEFAULT_KEYWORD}")
        parser.add_argument("--count", type=int, default=DEFAULT_COUNT,
                            help=f"Result count per query (1-10). Default: {DEFAULT_COUNT}")
        parser.add_argument("--sleep-sec", type=float, default=None,
                            help="Anti-bot sleep between requests (s). Default: "
                                 f"external_request_config JSON for {SERVICE} "
                                 f"(crawl={SLEEP_SEC}, search={SEARCH_SLEEP_SEC})")
        parser.add_argument("--out-root", type=str, default=None,
                            help="Output root dir. Default: <project>/temps/zhihu_news")
        parser.add_argument("--force", action="store_true",
                            help="Force re-download of every target, including cache-skip (older) ones.")
        # Extra ask families of the scheduled crawl (big_moves.py / periods.py).
        parser.add_argument("--no-big-mv", action="store_true",
                            help="Skip the big-drop / big-rise extra asks "
                                 "(cause / reaction / sectors / drivers / outlook).")
        parser.add_argument("--big-mv-pct", type=float,
                            default=big_moves.BIG_MV_CHANGE_PCT,
                            help=f"|change_pct| floor (percent) of a big drop/rise "
                                 f"day; 0 disables the extra asks. Default: "
                                 f"{big_moves.BIG_MV_CHANGE_PCT}")
        parser.add_argument("--big-mv-code", type=str,
                            default=big_moves.BIG_MV_INDEX,
                            help=f"The observed index of the big-move days. "
                                 f"Default: {big_moves.BIG_MV_INDEX} (上证指数)")
        parser.add_argument("--no-weekly", action="store_true",
                            help="Skip the weekly review asks (本周行情复盘).")
        parser.add_argument("--no-monthly", action="store_true",
                            help="Skip the monthly review asks (月度总结).")
        parser.add_argument("--no-latest", action="store_true",
                            help="Skip the date-less latest-news ask "
                                 f"({LATEST_QUERY}).")
        parser.add_argument("--backfill-cap", type=int, default=DEFAULT_BACKFILL_CAP,
                            help="Historical (cache-skip) misses fetched per run at "
                                 "most; the rest defer to the next run. 0 = no cap. "
                                 f"Default: {DEFAULT_BACKFILL_CAP}")
        # One-off question mode (News page question bar): plain --question is for
        # humans; --question-b64/--author-b64 is what the API route sends (see
        # _b64_arg for why).
        parser.add_argument("--question", type=str, default=None,
                            help="One-off search for this raw question text instead of the scheduled download.")
        parser.add_argument("--question-b64", type=str, default=None,
                            help="Same as --question but base64(utf-8) encoded (API route).")
        parser.add_argument("--author", type=str, default=None,
                            help="Question mode: keep only items whose AuthorName matches (case-insensitive).")
        parser.add_argument("--author-b64", type=str, default=None,
                            help="Same as --author but base64(utf-8) encoded (API route).")
        parser.add_argument("--no-comments", action="store_true",
                            help="Skip the per-item comments fetch (default: ON — comments of every "
                                 "kept item are stored in the artifact for text.news_comments).")

    def apply_args(self) -> None:
        if self.args.count < 1 or self.args.count > 10:
            self.parser.error("--count must be between 1 and 10")
        if self.args.lookback < 0:
            self.parser.error("--lookback must be >= 0")
        if self.args.big_mv_pct < 0:
            self.parser.error("--big-mv-pct must be >= 0")
        if self.args.backfill_cap < 0:
            self.parser.error("--backfill-cap must be >= 0")

    def run(self) -> None:
        """One download cycle — the former ``main()`` body (argparse parsing
        and the count/lookback validation are owned by the base template
        methods / ``apply_args``)."""
        question = self.args.question or _b64_arg(self.args.question_b64)
        with_comments = not self.args.no_comments
        if question:
            self.search_zhihu_question(
                question.strip(),
                get_api_key(),
                author=_b64_arg(self.args.author_b64) or self.args.author,
                count=self.args.count,
                sleep_sec=self.args.sleep_sec,
                out_dir=resolve_out_dir(str(Path(__file__).resolve()), OUTPUT_DIR_NAME, self.args.out_root),
                with_comments=with_comments,
            )
            return

        summary = self.download_zhihu_news(
            out_root=self.args.out_root,
            start_date=self.args.start_date,
            lookback=self.args.lookback,
            keyword=self.args.keyword,
            count=self.args.count,
            sleep_sec=self.args.sleep_sec,
            force=self.args.force,
            with_comments=with_comments,
            with_big_mv=not self.args.no_big_mv,
            big_mv_pct=self.args.big_mv_pct,
            big_mv_code=self.args.big_mv_code,
            with_weekly=not self.args.no_weekly,
            with_monthly=not self.args.no_monthly,
            with_latest=not self.args.no_latest,
            backfill_cap=self.args.backfill_cap,
        )
        logger.info(summary)


# ----------------------------------------------------------------------------
# CLI helper
# ----------------------------------------------------------------------------
def _b64_arg(value: Optional[str]) -> Optional[str]:
    """Decode a base64(utf-8) CLI value (--question-b64 / --author-b64).

    The API layer passes question/author this way: runPythonModule joins argv
    with spaces inside a bash -lc command line, so raw free text (spaces,
    quotes, $) would be mangled by shell parsing. altchars: the route sends
    the URL-SAFE alphabet (the cluster arg charset forbids '/') — decode
    both alphabets.
    """
    if not value:
        return None
    import base64
    return base64.b64decode(value, altchars=b"-_").decode("utf-8")


if __name__ == "__main__":
    ZhihuNewsDownload().execute()
