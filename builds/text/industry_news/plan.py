"""builds.text.industry_news.plan — the industry big-fluctuation
detection plan.

The events are THE CANONICAL ONES: this planner imports
``builds.text.big_market_mv.compute_big_mv_days`` — the exact derivation
the ``llm.llm_qa`` / ``text.news`` ``is_big_fluctuation`` flag pass runs
(|change| >= 3% on the pool-'all' mean_close composite AND Wilder RSI(3)
pinned at a rail, first qualifying day per industry surviving the 5-
trading-day cooldown) — so every explanation the build requests marks
an event day the AI page's flag already highlights, and every stored row
lands ``is_big_fluctuation = true`` on the next ``builds.text`` run.

Dedup: an event is planned only when NO llm.llm_qa row of ANY category
covers its (industry_id, qa_date) pair yet — the ai_daily movers' rows
(``market_daily``) and the removed legacy weekly backfill's rows
(``industry``) both count as coverage; their question texts never
collide with this build's (date+magnitude-embedded phrasing).
"""
from __future__ import annotations

import datetime
from typing import Dict, List, Set, Tuple

from _common.sql_views import render_sql_view
from builds.text.big_market_mv import (
    INDUSTRY_CLOSE_SQL,
    compute_big_mv_days,
)
from builds.text.qa_news_base import StoredAsk


def _verb(chg_pct: float) -> str:
    """The question's direction verb (the movers' vocabulary)."""
    return "上涨" if chg_pct > 0 else "下跌"


def build_question(label: str, event_date: datetime.date,
                   chg_pct: float) -> str:
    """The date+magnitude-embedded why-did-this-industry-move question.

    Deliberately distinct from BOTH predecessors so no stored row is
    ever matched/upserted in place: the ai_daily movers ask
    “X月X日{label}板块显著上涨的原因是什么？” (no year, no magnitude) and
    the removed legacy backfill asked “为什么{label}板块近半年大涨？
    （截至…）”, while this build embeds year + day move:
    “{Y}年{M}月{D}日{label}板块大幅上涨{chg}%，背后的原因是什么？”.
    """
    return (f"{event_date.year}年{event_date.month}月{event_date.day}日"
            f"{label}板块大幅{_verb(chg_pct)}{abs(chg_pct):.1f}%，"
            f"背后的原因是什么？")


class IndustryFluctuationPlanner:
    """Conn-scoped planner: the canonical surviving big-move days, minus
    the (industry, date) pairs any category already covers."""

    def __init__(self, conn) -> None:
        self._conn = conn

    async def _labels(self,
                      industry_ids: List[str]) -> Dict[str, str]:
        view = render_sql_view(
            "builds/text/industry_news/industry_labels",
            industry_ids=industry_ids)
        rows = await self._conn.fetch(view.sql, *view.params)
        return {r["industry_id"]: r["industry_label"] for r in rows}

    async def _stored_days(self) -> Set[Tuple[str, datetime.date]]:
        """{(industry_id, qa_day)} any category already covers."""
        view = render_sql_view(
            "builds/text/industry_news/stored_industry_days")
        rows = await self._conn.fetch(view.sql, *view.params)
        return {(r["industry_id"], r["qa_day"]) for r in rows}

    async def build(self) -> List[StoredAsk]:
        rows = await self._conn.fetch(INDUSTRY_CLOSE_SQL)
        kept = compute_big_mv_days(rows)  # (industry_id, date, chg, rsi3)
        stored = await self._stored_days()
        picked = [(ind, d, chg) for ind, d, chg, _r in kept
                  if (ind, d) not in stored]
        labels = await self._labels(sorted({ind for ind, _d, _c in picked}))
        return [StoredAsk(
            date=d, industry_id=ind, label=labels.get(ind, ind),
            question=build_question(labels.get(ind, ind), d, chg))
            for ind, d, chg in sorted(picked, key=lambda x: (x[1], x[0]))]
