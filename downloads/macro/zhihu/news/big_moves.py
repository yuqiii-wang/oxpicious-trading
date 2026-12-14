"""downloads.macro.zhihu.news.big_moves — big-drop / big-rise days -> extra queries.

The scheduled crawl asks ONE question per biz date — 如何看待…A股市场行情？ —
and the content API answers it with at most ``Count`` (10) items, no
pagination. On a day the broad index moved BIG those ten are the generic
daily pages only: the cause / reaction / sector / news-driver / outlook
posts rank under their own intents (probed 2026-11-27 on the 2025-04-07
crash — each intent returned a distinct set). This module OBSERVES such
days and widens them:

  observe — :meth:`BigMoveObserver.observe` reads the watched index's
            stored daily ``change_pct`` (``stats.v_index_daily``, default
            code ``BIG_MV_INDEX`` = 000001 上证指数 — the move the daily
            question is about) through the sql view
            ``downloads/macro/zhihu/news/big_moves/big_move_days`` and
            keeps the dates whose |change| reaches the floor
            (``BIG_MV_CHANGE_PCT``, 2%). The crawl moved into the
            news_daily tier 2026-11-28 — AFTER builds_daily's index
            build in the chain — so a same-day big move is observable
            the SAME night now (this doc long claimed the index build
            ran after this crawl — true only in the downloads_daily
            days, when the observation always lagged a day; the
            force-refresh lookback then carried each date to the next
            run).
  ladder  — the bigger the move, the more extra queries
            (:data:`BIG_MV_LADDER`): >= 2% the first 3 asks, >= 3% the
            first 4, >= 4% all 5 — each direction-worded (大涨 / 大跌,
            暴涨 / 暴跌 from ``BIG_MV_EXTREME_PCT``).
  targets — :meth:`BigMoveTargets.build` makes one artifact per
            (date, ask): ``<keyword>_bigmv_<date>_q<n>.json`` under
            ``temps/zhihu_news/``, validated like the daily artifact
            (exact title date OR no date, EditTime within the ±3-day
            window) and loaded by builds.text like any other zhihu JSON —
            the cross-artifact ContentID dedup there drops the overlap
            with the daily artifact. Dates inside the lookback window
            force-refresh; older ones cache-skip.

A failed observation (DB unreachable, missing view) never kills the
crawl: :meth:`download_zhihu_news
<downloads.macro.zhihu.news.ZhihuNewsDownload.download_zhihu_news>`
catches it and runs the daily targets alone.
"""
from __future__ import annotations

import asyncio
import datetime
import logging
from pathlib import Path
from typing import Any, Dict, List, Sequence

from downloads.macro.zhihu.news.data_definitions import (
    SIDE_DROP,
    SIDE_RISE,
    BigMoveDay,
)

logger = logging.getLogger("zhihu_news")

# The observed index: 000001 = 上证指数, the move the daily question asks about.
BIG_MV_INDEX = "000001"
# |change_pct| floor (PERCENT) of a big drop / big rise day.
BIG_MV_CHANGE_PCT = 2.0
# |move| (percent) -> how many of BIG_MV_QUERIES the date gets, top rung
# first. 上证 moved >= 2% on ~13 days a year, >= 3% on ~3 (2020-2026).
BIG_MV_LADDER = ((4.0, 5), (3.0, 4), (2.0, 3))
# From this |move| the wording turns extreme (暴跌 / 暴涨).
BIG_MV_EXTREME_PCT = 4.0
BIG_MV_SQL_VIEW = "downloads/macro/zhihu/news/big_moves/big_move_days"
BIG_MV_KIND = "bigmv"

# The extra asks, most important first — the ladder takes a prefix.
BIG_MV_QUERIES = (
    "{y}年{m}月{d}日A股{move}的原因是什么？",
    "如何看待{y}年{m}月{d}日A股{move}？",
    "{y}年{m}月{d}日A股{move}哪些板块{lead}？",
    "{y}年{m}月{d}日A股{move}有什么{driver}？",
    "{y}年{m}月{d}日A股{move}后市怎么走？",
)
_WORDS = {
    SIDE_RISE: {"move": "大涨", "extreme": "暴涨",
                "lead": "领涨", "driver": "利好"},
    SIDE_DROP: {"move": "大跌", "extreme": "暴跌",
                "lead": "领跌", "driver": "利空"},
}


def extra_query_count(change_pct: float,
                      min_pct: float = BIG_MV_CHANGE_PCT) -> int:
    """How many extra asks a *change_pct* (percent) day earns — 0 below *min_pct*.

    The first ladder rung the |move| reaches decides; a move above the
    floor but under the ladder's lowest rung (a lowered ``--big-mv-pct``)
    gets that lowest rung's count.
    """
    magnitude = abs(change_pct)
    if magnitude < min_pct:
        return 0
    for rung_pct, count in BIG_MV_LADDER:
        if magnitude >= rung_pct:
            return count
    return BIG_MV_LADDER[-1][1]


def build_big_mv_queries(day: BigMoveDay,
                         min_pct: float = BIG_MV_CHANGE_PCT) -> List[str]:
    """The dated, direction-worded extra asks for *day* (ladder prefix)."""
    count = extra_query_count(day.change_pct, min_pct)
    if count == 0:
        return []
    words = dict(_WORDS[day.side])
    if abs(day.change_pct) >= BIG_MV_EXTREME_PCT:
        words["move"] = words["extreme"]
    template_args = {"y": day.date.year, "m": day.date.month,
                     "d": day.date.day, **words}
    return [q.format(**template_args) for q in BIG_MV_QUERIES[:count]]


def big_mv_artifact_path(out_dir: Path, keyword: str, day: BigMoveDay,
                         n: int) -> Path:
    """``<keyword>_bigmv_<date>_q<n>.json`` — the n-th ask of *day*."""
    return out_dir / (
        f"{keyword}_bigmv_{day.date.strftime('%Y-%m-%d')}_q{n}.json")


# ----------------------------------------------------------------------------
# Observation
# ----------------------------------------------------------------------------
class BigMoveObserver:
    """Reads the watched index's big-drop / big-rise days from the DB.

    Read-only, through the sql view
    ``downloads/macro/zhihu/news/big_moves/big_move_days`` on the asyncpg
    read replica (rendered views carry ``$n`` placeholders — asyncpg's
    native form, the repo-standard read path). Raises on a DB / view
    failure — the crawl catches it and runs without extras.
    """

    def __init__(self, *, code: str = BIG_MV_INDEX,
                 min_pct: float = BIG_MV_CHANGE_PCT) -> None:
        self.code = code
        self.min_pct = min_pct

    async def observe_async(self, start: datetime.date,
                            end: datetime.date) -> List[BigMoveDay]:
        """Big-move days in ``[start, end]``, newest first (may be empty)."""
        from _common.db_commons import get_read_db_connection_async
        from _common.sql_views import render_sql_view

        rendered = render_sql_view(
            BIG_MV_SQL_VIEW, code=self.code, min_abs_pct=self.min_pct,
            start_date=start, end_date=end)
        conn = await get_read_db_connection_async()
        try:
            rows = await conn.fetch(rendered.sql, *rendered.params)
        finally:
            await conn.close()
        return [BigMoveDay(date=r["date"], change_pct=float(r["change_pct"]))
                for r in rows]

    def observe(self, start: datetime.date,
                end: datetime.date) -> List[BigMoveDay]:
        """:meth:`observe_async` behind the crawl's synchronous flow."""
        return asyncio.run(self.observe_async(start, end))


# ----------------------------------------------------------------------------
# Targets
# ----------------------------------------------------------------------------
class BigMoveTargets:
    """Expands observed big-move days into crawl targets.

    Each target is one ask of one day (``{"date", "path", "force", "kind",
    "query", "window"}`` — the crawl loop's unit): *forced_dates* (the
    daily lookback window) keep refreshing, every other day cache-skips.
    """

    def build(self, days: Sequence[BigMoveDay], *, out_dir: Path,
              keyword: str, start: datetime.date, today: datetime.date,
              forced_dates: Sequence[datetime.date],
              min_pct: float = BIG_MV_CHANGE_PCT) -> List[Dict[str, Any]]:
        targets: List[Dict[str, Any]] = []
        forced = set(forced_dates)
        observed = 0
        for day in days:  # newest first, as observed
            if day.date < start or day.date > today:
                continue
            queries = build_big_mv_queries(day, min_pct)
            if not queries:
                continue
            observed += 1
            for n, query in enumerate(queries, start=1):
                targets.append({
                    "date": day.date,
                    "path": big_mv_artifact_path(out_dir, keyword, day, n),
                    "force": day.date in forced,
                    "kind": BIG_MV_KIND,
                    "query": query,
                    "window": None,
                })
        if observed:
            logger.info("  big-move days in scope: %d -> %d extra ask(s)",
                        observed, len(targets))
        return targets
