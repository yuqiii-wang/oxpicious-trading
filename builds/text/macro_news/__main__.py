"""builds.text.macro_news — the macro big-move news + Q&A build (DAILY).

The MACRO analog of the ai_daily industry movers (user-directed 2026-12-04
"check big rises and drops in macro, then manually make macro llm qa to
explain them … must request through existing llm qa"): the planner
(``plan.py``) finds the macro panel's big daily rises and drops (the 8
global instruments + the 4 US headline indexes + the US treasury
curve's watch tenors), and EVERY explanation is REQUESTED THROUGH THE
EXISTING llm qa flow — the online-search summarize agent
(``llm_agents.online_search_summary``, the zhipu web-search provider the
movers asks ride) storing through ``OnlineSearchSummaryStore`` /
``llm_agents.llm_qa.upsert_qa`` into ``llm.llm_qa``:

  * category ``macro``, ``qa_date`` = the event date (Asia/Shanghai
    midnight — the AI page maps it to the latest A-share trading day on
    or before it), language zh, llm_model = the answering model;
  * the ask's reference hits become text.news rows + the answer's
    news-group provenance + llm.llm_qa_refs rows (``resolve=False`` — the
    hits are stored as the response's own echo metadata, network-free
    beyond the search itself, exactly what the ai_daily loader stores)
    — one ask carries both halves of the task, the news AND the Q&A;
  * ``request_ids`` backlink per ask (``collect_request_ids`` — this
    flow's own llm.llm_requests chat-completions ids; the store-time
    window races the async request-log writer, so a post-run pass pairs
    every still-empty row with its logged chat request by payload —
    the shared ``QaNewsBuild`` engine).

A MISSING-DATE build, not an archive (user-directed 2026-12-04 "the
archive is only for downloads … for builds only implement missing date
data builds"): each run plans the full event universe (367 event days
over the panel era 2020-01-03 →, never a recent-date window) and builds
only the event dates whose question is not stored yet — the first
(manual) run fills the history, and each nightly run builds only the new
event dates and converges provider-timeout gaps. ``--force`` purges the
category's rows (refs cascade; the orphaned 'qa: ' news groups cleaned)
and rebuilds every planned event. ``--archive`` (user-directed
2026-12-16) is a declared NO-OP — a generated-question planner has no
staged source-of-record to compare; the stored-questions skip already
recompares the full plan every run (see qa_news_base.run).

Orchestration: a DAILY task (scripts/orchestration/news_daily.json step
7, service_config freq ``daily``) — the chain runs news_daily after
builds_daily, so the day's macro bars (builds.macro / builds.us_macro)
are stored before the planner reads them.
"""
from __future__ import annotations

from typing import List

from builds.text.qa_news_base import (
    QaNewsBuild,
    StoredAsk,
)


class MacroNewsBuild(QaNewsBuild):
    """``python -m builds.text.macro_news`` — plan the macro big
    moves, build the missing event dates through the existing llm qa
    flow."""

    CATEGORY = "macro"
    SERVICE = "builds.text.macro_news"

    async def plan_asks(self, conn) -> List[StoredAsk]:
        from builds.text.macro_news.plan import MacroMovePlanner
        planned = await MacroMovePlanner(conn).build()
        return [StoredAsk(date=a.date, question=a.question)
                for a in planned]


if __name__ == "__main__":
    MacroNewsBuild().execute()
