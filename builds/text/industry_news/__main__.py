"""builds.text.industry_news — the industry big-fluctuation news + Q&A
build (DAILY) — user-directed 2026-12-03 "write more llm qa to fill up
industry some big fluctuations news and qa".

The INDUSTRY sibling of the debt news build: the planner imports the
canonical ``compute_big_mv_days`` (the is_big_fluctuation flag's own
derivation — |change| >= 3% + Wilder RSI(3) at a rail, 5-trading-day
cooldown per industry, 2026-12-03 probe: 680 surviving events across
106 industries, 674 not yet covered by any category) and every event
day's explanation is REQUESTED THROUGH THE EXISTING llm qa flow (the
shared ``QaNewsBuild`` engine — zhipu web-search summarize storing
into ``llm.llm_qa``):

  * category ``industry_fluctuation`` (own category — never matches the
    ai_daily movers' ``market_daily`` cooldown/weekly-gate queries),
    ``industry_id`` / ``sector_id`` pinned per event, ``qa_date`` = the
    event date, language zh;
  * the ask's reference hits become text.news rows (taxonomy-tagged) +
    the answer's news-group provenance + llm.llm_qa_refs rows;
  * every stored row lands ``is_big_fluctuation = true`` on the next
    ``builds.text`` run (the flag pass matches the same (industry,
    qa_date) pairs this build planned).

A MISSING-DATE build, not an archive (user-directed 2026-12-04 "the
archive is only for downloads … for builds only implement missing date
data builds"): each run plans the full event universe and builds only
the events not covered yet (the planner drops (industry, date) pairs
any category covers, the engine the stored questions), so the first
(manual) run fills the history and each nightly run builds only the new
event dates and converges provider-timeout gaps. ``--force`` purges the
build's own category and rebuilds everything. ``--archive``
(user-directed 2026-12-16) is a declared NO-OP — a generated-question
planner has no staged source-of-record to compare; the stored-questions
skip already recompares the full plan every run (see qa_news_base.run).

Orchestration: a DAILY task (scripts/orchestration/news_daily.json step
6, service_config freq ``daily``) — until 2026-12-04 the ONCE archive
task ``builds.text.industry_news_archive`` (builds_once step 4).
"""
from __future__ import annotations

from typing import List

from builds.text.industry_news.plan import (
    IndustryFluctuationPlanner,
)
from builds.text.qa_news_base import (
    QaNewsBuild,
    StoredAsk,
)


class IndustryNewsBuild(QaNewsBuild):
    """``python -m builds.text.industry_news`` — plan the
    industries' big-fluctuation days, build the missing event dates
    through the existing llm qa flow."""

    CATEGORY = "industry_fluctuation"
    SERVICE = "builds.text.industry_news"

    async def plan_asks(self, conn) -> List[StoredAsk]:
        return await IndustryFluctuationPlanner(conn).build()


if __name__ == "__main__":
    IndustryNewsBuild().execute()
