"""builds.text.debt_news — the debt big-move news + Q&A build (DAILY).

The DEBT analog of the ai_daily industry movers (user-directed 2026-12-03
"check big rises and drops in debt, then manually make debt llm qa to
explain them … must request through existing llm qa"): the planner
(``plan.py``) finds the debt market's big daily rises and drops across
its headline series, credit curves AND the CFETS-SHCH CDS indexes
(user-directed 2026-12-07 "check and implement news and ai daily to run
that on large fluctuations of CDS Indexes (CFETS-SHCH CDS指数)" —
stats.debt_cds, the 1Y/3Y/5Y benchmark tenors of all five indexes),
and EVERY explanation is REQUESTED THROUGH THE
EXISTING llm qa flow — the online-search summarize agent
(``llm_agents.online_search_summary``, the zhipu web-search provider the
movers asks ride) storing through ``OnlineSearchSummaryStore`` /
``llm_agents.llm_qa.upsert_qa`` into ``llm.llm_qa``:

  * category ``debt``, ``qa_date`` = the event date (Asia/Shanghai
    midnight — the AI page maps it to the latest A-share trading day on
    or before it), language zh, llm_model = the answering model;
  * the ask's reference hits become text.news rows + the answer's
    news-group provenance + llm.llm_qa_refs rows (``resolve=False`` — the
    hits are stored as the response's own echo metadata, network-free
    beyond the search itself, exactly what the ai_daily loader stores);
  * ``request_ids`` backlink per ask (``collect_request_ids`` — this
    flow's own llm.llm_requests chat-completions ids; the store-time
    window races the async request-log writer, so a post-run pass pairs
    every still-empty row with its logged chat request by payload —
    the shared ``QaNewsBuild`` engine).

A MISSING-DATE build, not an archive (user-directed 2026-12-04 "the
archive is only for downloads … for builds only implement missing date
data builds"): each run plans the full event universe and builds only
the event dates whose question is not stored yet — the first (manual)
run filled the 2020-2026 history, and each nightly run builds only the
new event dates and converges provider-timeout gaps. ``--force`` purges
the category's rows (refs cascade; the orphaned 'qa: ' news groups
cleaned) and rebuilds every planned event. ``--archive`` (user-directed
2026-12-16) is a declared NO-OP — a generated-question planner has no
staged source-of-record to compare; the stored-questions skip already
recompares the full plan every run (see qa_news_base.run).

Orchestration: a DAILY task (scripts/orchestration/news_daily.json step
5, service_config freq ``daily``) — until 2026-12-04 the ONCE archive
task ``builds.text.debt_news_archive`` (builds_once step 3). The shared
flow lives in ``builds.text.qa_news_base`` (the siblings:
``builds.text.industry_news``, ``builds.text.macro_news``).
"""
from __future__ import annotations

import datetime
from typing import List

from _common.sql_views import render_sql_view
from builds.text.qa_news_base import (
    QaNewsBuild,
    StoredAsk,
)


class DebtNewsBuild(QaNewsBuild):
    """``python -m builds.text.debt_news`` — plan the debt big
    moves, build the missing event dates through the existing llm qa
    flow."""

    CATEGORY = "debt"
    SERVICE = "builds.text.debt_news"

    async def plan_asks(self, conn) -> List[StoredAsk]:
        from builds.text.debt_news.plan import DebtMovePlanner
        planned = await DebtMovePlanner(conn).build()
        return [StoredAsk(date=a.date, question=a.question)
                for a in planned]


if __name__ == "__main__":
    DebtNewsBuild().execute()
