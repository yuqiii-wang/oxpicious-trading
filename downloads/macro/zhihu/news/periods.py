"""downloads.macro.zhihu.news.periods — weekly / monthly review targets.

The scheduled crawl's daily question (如何看待…日A股市场行情？) never
asks about a WEEK or a MONTH, so the periodic reviews — 本周行情复盘,
月度总结 — never enter the corpus. This module adds one target per
calendar week and per calendar month:

  windows — :meth:`PeriodPlanner.windows` walks the weeks (Mon..Sun) and
            the calendar months from the run date back to the crawl's
            start floor, newest first. A window with no trading day yet
            (a holiday week, a month still ahead) yields none. The
            window's ANCHOR is its last trading day so far — the date the
            date-anchored ask names.
  asks    — the first ask of each kind is date-anchored and works for any
            window; the content API anchors on the date, so a plain
            date-worded weekly question returns only that Friday's DAILY
            pages (probed 2026-11-27) — the 复盘 / 总结 framing is what
            surfaces the reviews. Windows still receiving their reviews
            (through the window's last day + grace) ALSO get the natural
            date-less ask, which is the strongest recall for the latest
            window only (older windows would just pay a request for
            results the validation window then rejects).
  refresh — a window force-refreshes while ``today <= end + grace``
            (weekly reviews land over the weekend / Monday, monthly ones
            at month end and in the first days of the next month), then
            cache-skips like the older daily dates.
  targets — :meth:`PeriodPlanner.build` makes one artifact per ask:
            ``<keyword>_<kind>_<key>[_q<n>].json`` (key ``2026-W48`` /
            ``2026-11``) under ``temps/zhihu_news/``. The items are
            validated against the window (see
            ``validate_window_items`` in the downloader package) and
            dated by their own EditTime when builds.text loads them.
"""
from __future__ import annotations

import datetime
import logging
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from _common._holidays_and_weekdays import last_business_day

from downloads.macro.zhihu.news.data_definitions import (
    MONTHLY,
    WEEKLY,
    PeriodWindow,
)

logger = logging.getLogger("zhihu_news")

# The asks per kind — [0] is the date-anchored one (every window), the
# rest are natural phrasings for the windows still receiving reviews.
WEEKLY_QUERIES = ("A股本周行情复盘 {y}年{m}月{d}日当周", "本周A股行情总结")
MONTHLY_QUERIES = ("{y}年{m}月A股月度总结", "如何看待{y}年{m}月A股市场行情？")
_QUERIES: Dict[str, Tuple[str, ...]] = {WEEKLY: WEEKLY_QUERIES,
                                        MONTHLY: MONTHLY_QUERIES}


def week_bounds(d: datetime.date) -> Tuple[datetime.date, datetime.date]:
    """The Mon..Sun week containing *d*."""
    start = d - datetime.timedelta(days=d.weekday())
    return start, start + datetime.timedelta(days=6)


def month_bounds(d: datetime.date) -> Tuple[datetime.date, datetime.date]:
    """The calendar month containing *d*."""
    start = d.replace(day=1)
    if start.month == 12:
        nxt = start.replace(year=start.year + 1, month=1)
    else:
        nxt = start.replace(month=start.month + 1)
    return start, nxt - datetime.timedelta(days=1)


_BOUNDS: Dict[str, Callable[[datetime.date], Tuple[datetime.date, datetime.date]]] = {
    WEEKLY: week_bounds, MONTHLY: month_bounds}


def period_artifact_path(out_dir: Path, keyword: str, window: PeriodWindow,
                         n: int) -> Path:
    """``<keyword>_<kind>_<key>.json`` (the anchored ask; ``_q<n>`` after)."""
    suffix = "" if n == 1 else f"_q{n}"
    return out_dir / f"{keyword}_{window.kind}_{window.key}{suffix}.json"


class PeriodPlanner:
    """Builds the weekly / monthly crawl targets of one run.

    Pure date arithmetic + ask formatting (the trading calendar decides
    the anchors); no I/O. Each target is one ask of one window
    (``{"date", "path", "force", "kind", "query", "window"}`` — the crawl
    loop's unit), ``window`` carrying the :class:`PeriodWindow` the
    items are validated against.
    """

    def window(self, kind: str, ref: datetime.date,
               today: datetime.date) -> Optional[PeriodWindow]:
        """The *kind* window containing *ref*; None with no trading day yet."""
        start, end = _BOUNDS[kind](ref)
        anchor = last_business_day(min(end, today))
        if anchor < start:
            return None  # holiday week / the whole window is still ahead
        return PeriodWindow(kind=kind, start=start, end=end, anchor=anchor)

    def windows(self, kind: str, *, start_floor: datetime.date,
                today: datetime.date) -> List[PeriodWindow]:
        """Every *kind* window from the one holding *start_floor* to *today*'s.

        Newest first. Windows without a trading day so far are skipped.
        """
        out: List[PeriodWindow] = []
        cursor = today
        while True:
            start, end = _BOUNDS[kind](cursor)
            if end < start_floor:
                break
            window = self.window(kind, cursor, today)
            if window is not None:
                out.append(window)
            cursor = start - datetime.timedelta(days=1)
        return out

    def is_live(self, window: PeriodWindow, today: datetime.date) -> bool:
        """True while the window still receives its reviews (end + grace)."""
        return today <= window.end + datetime.timedelta(days=window.grace_days)

    def queries(self, window: PeriodWindow, *, live: bool) -> List[str]:
        """The asks for *window*: the anchored one, plus the natural ones
        while it is still receiving reviews."""
        anchor = window.anchor
        templates = _QUERIES[window.kind] if live else _QUERIES[window.kind][:1]
        return [t.format(y=anchor.year, m=anchor.month, d=anchor.day)
                for t in templates]

    def build(self, kind: str, *, out_dir: Path, keyword: str,
              start_floor: datetime.date, today: datetime.date,
              force: bool = False) -> List[Dict[str, Any]]:
        """The crawl targets of every *kind* window, newest first."""
        targets: List[Dict[str, Any]] = []
        for window in self.windows(kind, start_floor=start_floor, today=today):
            live = self.is_live(window, today)
            for n, query in enumerate(self.queries(window, live=live), start=1):
                targets.append({
                    "date": window.anchor,
                    "path": period_artifact_path(out_dir, keyword, window, n),
                    "force": force or live,
                    "kind": kind,
                    "query": query,
                    "window": window,
                })
        logger.info("  %s windows since %s: %d -> %d ask(s) (%d refreshing)",
                    kind, start_floor,
                    len({t["window"].key for t in targets}), len(targets),
                    len({t["window"].key for t in targets if t["force"]}))
        return targets
