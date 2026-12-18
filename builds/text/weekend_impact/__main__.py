"""builds.text.weekend_impact — the WEEKEND news + QA impact check
(user-directed 2026-12-06 "add for news and ai daily that for weekday
should check news and qa together with market movements, on weekend add
check what news and qa that could have impact on financial market, in
other words, there are modes: existing untouched weekday mode, and
added a new mode weekend mode").

The weekend MODE of the news-and-AI-daily feature. The weekday mode —
the nightly chain's news_daily tier (the crawls' big-move extra asks,
the debt / industry_fluctuation / macro explain-why builds, the
``is_big_fluctuation`` flag pass) — checks news and QA TOGETHER WITH
MARKET MOVEMENTS on every A-share trading night and stays untouched.
The weekend mode runs where that chain cannot reach (the nightly pass
skips non-trading days): each Saturday night the maintainer's
news_weekend job drives this build over the week's ACCUMULATED news
and QA — no movement detection, no fresh crawls — and stores, through
the SAME existing llm qa flow as the weekday builds (the shared
``QaNewsBuild`` engine — zhipu web-search summarize via
``OnlineSearchSummaryStore`` into ``llm.llm_qa``), the forward-looking
check:

  * category ``weekend_impact`` (own category — the AI page renders it
    with the rest; ``qa_date`` is the grain's Saturday midnight, which
    the page maps back to that grain's Friday);
  * per weekend grain ONE whole-market aggregate ask (the week's top
    news titles + the week's stored QA questions as context) plus the
    top industries' own asks — what could these have impact on the
    financial market, which sectors/assets, which direction, why;
    every question stays COMPACT (it IS the search query — the
    provider recommends ~70 chars) while the week's material rides as
    the ask's ``context`` block, anchored into the summarize step
    ahead of the references (the AI Ask chart adviser's mechanism,
    via the shared engine's ``StoredAsk.context`` — the weekday asks
    carry none and take the plain summarize unchanged);
  * TWO grains planned (this Saturday + last, each over its ``[W−7,
    W−1]`` week): the engine skips the questions already stored, so a
    missed or failed weekend converges on the next run instead of being
    lost with the moving window.

A MISSING-DATE build like its weekday siblings, never an archive: each
run plans the two grains' FULL ask universe and builds only the asks
whose question is not stored yet. ``--force`` purges the category and
rebuilds both grains. ``--archive`` (user-directed 2026-12-16) is a
declared NO-OP — a generated-question planner has no staged
source-of-record to compare; the stored-questions skip already
recompares the full plan every run (see qa_news_base.run).

Orchestration: a WEEKEND task (scripts/orchestration/news_weekend.json,
service_config freq ``weekly``) — the maintainer's news_weekend job
drives it Saturday nights, handed over from the strategy weekly task.
"""
from __future__ import annotations

from typing import List

from builds.text.qa_news_base import (
    QaNewsBuild,
    StoredAsk,
)
from builds.text.weekend_impact.plan import WeekendImpactPlanner


class WeekendImpactBuild(QaNewsBuild):
    """``python -m builds.text.weekend_impact`` — plan the weekend
    grains' impact asks over the accumulated news and QA, build the
    missing ones through the existing llm qa flow."""

    CATEGORY = "weekend_impact"
    SERVICE = "builds.text.weekend_impact"

    async def plan_asks(self, conn) -> List[StoredAsk]:
        return await WeekendImpactPlanner(
            conn, exclude_category=self.CATEGORY).build()


if __name__ == "__main__":
    WeekendImpactBuild().execute()
