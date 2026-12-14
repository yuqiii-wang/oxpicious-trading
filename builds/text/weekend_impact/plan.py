"""builds.text.weekend_impact.plan — the weekend impact-check plan.

The planner reads the week's ACCUMULATED news and QA — the visible
``text.news`` rows (the News feed's default exclusions applied:
fake-flagged digestions and blocklisted origins) and the week's stored
``llm.llm_qa`` questions — and turns them into forward-looking asks:
what could these have impact on the financial market. No
market-movement detection here — that is the weekday builds' trade
(debt / industry_fluctuation / macro explain a DETECTED move); the
weekend mode has no move to explain, it checks what the week's material
could do to the market next.

GRAINS: a run plans TWO weekend grains — the most recent Saturday W
(today when the run fires on the Saturday) and W−7 — each over its own
window ``[W−7, W−1]`` (the week ending that grain's Friday). The engine
skips the questions a previous pass already stored, so the extra grain
is free on a healthy Saturday and CONVERGES a missed or failed one on
the next run — a week whose asks never built is not lost with the
moving window (the movers rule: provider gaps converge on later runs).
Question texts embed the grain date and window, so they are unique per
(grain, ask) and never match a stored row in place (the industry build's
phrasing discipline).

ASKS per grain (bounded — the count is constant regardless of the
week's volume): one whole-market aggregate ask and one ask per
top-covered industry. Each QUESTION stays compact — inside the search
provider's recommended ~70 chars, because the question IS the search
query in the compose flow — while the week's material (the news titles,
big-fluctuation articles first, plus the aggregate's stored QA
questions) rides as the ask's ``context`` block, anchored into the
summarize step ahead of the references (the AI Ask chart adviser's
mechanism, supported by the shared engine's ``StoredAsk.context``).
"""
from __future__ import annotations

import datetime
from typing import Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from _common.sql_views import render_sql_view
from builds.text.qa_news_base import StoredAsk

SHANGHAI_TZ = ZoneInfo("Asia/Shanghai")

# A grain's news window: [W-7, W-1] — the week ending the grain's Friday.
WINDOW_DAYS = 7

# The grains one run plans: the most recent Saturday + the one before
# (the convergence grain — a missed weekend builds on the next run).
GRAINS = 2

# Per-grain ask bounds: the aggregate ask plus the top-covered
# industries' own asks; the embedded context lines are capped so a
# heavy news week cannot blow up the question length.
MAX_INDUSTRY_ASKS = 10
MAX_NEWS_LINES = 10
MAX_QA_LINES = 10

# Per-line truncation — titles run to ~5 KB in text.news, QA questions
# to ~2 KB; a context line carries the gist, not the full text.
TITLE_MAX = 80
QUESTION_MAX = 100


def _china_today() -> datetime.date:
    return datetime.datetime.now(SHANGHAI_TZ).date()


def _last_saturday(today: datetime.date) -> datetime.date:
    """The most recent Saturday on or before ``today`` (weekday():
    Monday == 0, Saturday == 5)."""
    return today - datetime.timedelta(days=(today.weekday() - 5) % 7)


def _clip(text: Optional[str], limit: int) -> str:
    """One context line's text, trimmed to the limit (an ellipsis marks
    the cut)."""
    text = (text or "").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _news_line(row) -> str:
    """One embedded news line: “M月D日<title>”."""
    d = row["date"]
    return f"{d.month}月{d.day}日{_clip(row['title'], TITLE_MAX)}"


def _window_span(window_start: datetime.date,
                 window_end: datetime.date) -> str:
    return (f"{window_start.month}月{window_start.day}日至"
            f"{window_end.month}月{window_end.day}日")


def _aggregate_question(grain: datetime.date,
                        window_start: datetime.date,
                        window_end: datetime.date) -> str:
    """The whole-market ask — the compact search query (the week's
    material rides as the ask's context, never in the query: the
    provider recommends ~70 search chars). Grain-embedded so reruns
    skip and no stored row ever matches in place."""
    return (f"{grain.year}年{grain.month}月{grain.day}日"
            f"过去一周（{_window_span(window_start, window_end)}）"
            "的消息和问答中，哪些可能对金融市场产生影响？")


def _aggregate_context(news_lines: Sequence[str],
                       qa_lines: Sequence[str]) -> Optional[str]:
    """The aggregate ask's material block: the week's top news titles
    plus the week's stored QA questions (the QA half of “news and
    qa”)."""
    parts = []
    if news_lines:
        parts.append("本周市场消息：" + "；".join(news_lines))
    if qa_lines:
        parts.append("本周市场问答：" + "；".join(qa_lines))
    return "。".join(parts) + "。" if parts else None


def _industry_question(grain: datetime.date, label: str) -> str:
    """One industry's compact ask (its news list rides as context)."""
    return (f"{grain.year}年{grain.month}月{grain.day}日"
            f"过去一周{label}板块的消息可能对金融市场产生什么影响？")


def _industry_context(label: str, news_lines: Sequence[str]) -> str:
    """One industry's material block: its week's news list."""
    return f"本周{label}板块消息：" + "；".join(news_lines) + "。"


class WeekendImpactPlanner:
    """Conn-scoped planner: the weekend grains' impact asks over the
    weeks' accumulated news and QA."""

    def __init__(self, conn, exclude_category: str) -> None:
        self._conn = conn
        self._exclude_category = exclude_category

    async def build(self) -> List[StoredAsk]:
        """The planned asks, date-ordered (older grain first) — the
        FULL weekend universe of the last two grains; which of them are
        missing is the engine's question, never the planner's."""
        saturday = _last_saturday(_china_today())
        asks: List[StoredAsk] = []
        for i in range(GRAINS):
            grain = saturday - datetime.timedelta(days=WINDOW_DAYS * i)
            asks.extend(await self._grain_asks(grain))
        # Deterministic order per grain: the aggregate ask first (its
        # industry_id is None), then the industries alphabetically.
        asks.sort(key=lambda a: (a.date, a.industry_id is not None,
                                 a.industry_id or ""))
        return asks

    async def _grain_asks(self, grain: datetime.date) -> List[StoredAsk]:
        window_start = grain - datetime.timedelta(days=WINDOW_DAYS)
        window_end = grain - datetime.timedelta(days=1)
        news = await self._week_news(window_start, window_end)
        qa = await self._week_qa(window_start, window_end)
        if not news and not qa:
            return []
        news_lines = _aggregate_news_lines(news)
        qa_lines = [_clip(r["question"], QUESTION_MAX) for r in qa]
        asks = [StoredAsk(
            date=grain,
            question=_aggregate_question(grain, window_start, window_end),
            context=_aggregate_context(news_lines, qa_lines))]
        for industry_id, label, rows in _industry_picks(news):
            asks.append(StoredAsk(
                date=grain, industry_id=industry_id, label=label,
                question=_industry_question(grain, label),
                context=_industry_context(
                    label, [_news_line(r) for r in rows])))
        return asks

    async def _week_news(self, window_start: datetime.date,
                         window_end: datetime.date):
        view = render_sql_view(
            "builds/text/weekend_impact/week_news",
            window_start=window_start, window_end=window_end)
        return await self._conn.fetch(view.sql, *view.params)

    async def _week_qa(self, window_start: datetime.date,
                       window_end: datetime.date):
        view = render_sql_view(
            "builds/text/weekend_impact/week_qa_questions",
            window_start=window_start, window_end=window_end,
            exclude_category=self._exclude_category)
        return await self._conn.fetch(view.sql, *view.params)


def _aggregate_news_lines(news) -> List[str]:
    """The aggregate ask's news lines: the week's big-fluctuation
    articles first (the market movers), then the newest; capped."""
    picked = sorted(news, key=lambda r: (not r["is_big_fluctuation"],
                                         -r["date"].toordinal()))
    return [_news_line(r) for r in picked[:MAX_NEWS_LINES]]


def _industry_picks(news) -> List[Tuple[str, str, list]]:
    """The per-industry asks: the top-covered industries of the window
    (count desc, id asc as the tiebreak), each with its own rows newest
    first, capped per ask."""
    by_industry: Dict[str, list] = {}
    labels: Dict[str, str] = {}
    for row in news:
        industry_id = row["industry_id"]
        if not industry_id:
            continue
        by_industry.setdefault(industry_id, []).append(row)
        if row["industry_label"] and industry_id not in labels:
            labels[industry_id] = row["industry_label"]
    ranked = sorted(by_industry.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    return [(industry_id, labels.get(industry_id, industry_id),
             sorted(rows, key=lambda r: -r["date"].toordinal())
             [:MAX_NEWS_LINES])
            for industry_id, rows in ranked[:MAX_INDUSTRY_ASKS]]
