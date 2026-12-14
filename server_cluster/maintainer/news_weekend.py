"""server_cluster.maintainer.news_weekend — the Saturday-night NEWS
weekly task: the weekend news + QA impact check.

User-directed 2026-12-06 ("add for news and ai daily that for weekday
should check news and qa together with market movements, on weekend add
check what news and qa that could have impact on financial market …
there are modes: existing untouched weekday mode, and added a new mode
weekend mode"). The weekday mode is the nightly chain's news_daily tier
— trading days only (the chain's pass skips non-trading days), so a
WEEKEND cadence cannot ride it; like the weekend downloads and the
strategy weekly task, the cadence owner is THIS job.

The job drives ``scripts/orchestration/news_weekend.json`` — one step,
``builds.text.weekend_impact``: the shared QaNewsBuild engine over the
week's accumulated news and QA (category ``weekend_impact`` — the
forward-looking check: what could the week's news and QA have impact on
the financial market; the weekday mode's explain-why builds stay
untouched). The build reads stored rows only — no crawls — so the step
is minutes, bounded by its per-grain ask cap.

FIRE-GROUP ORDER: the 20:00 Asia/Shanghai weekend group, registered
AFTER ``strategy_weekend`` — the serial scheduler thread hands over
from the weekend downloads crawl to the trainer to THIS build (a later
fire time of its own would be MISSED whenever an earlier job was still
polling; see the base module). It needs nothing from the two earlier
passes — it reads the week's rows the Friday-night news_daily tier
stored — but running last keeps the long crawl and the trainer first.
Non-Saturday fires skip (force bypasses); a missed Saturday converges
on the next one (the build plans the previous weekend grain too, so a
skipped Saturday's week still gets built the following week).

``MAINTAINER_NEWS_WEEKEND_AT`` (env, ``HH:MM`` China time) overrides
the fire time for testing — keep it in the 20:00 group for the hand-
over (an earlier time runs the task BEFORE the crawl, a later one is
missed when an earlier job overruns it);
``MAINTAINER_NEWS_WEEKEND_TIER_TIMEOUT_S`` (env, seconds) the wait cap.
"""
from __future__ import annotations

from server_cluster.maintainer.weekend_tier import (
    DEFAULT_FIRE_AT, SaturdayTierJob)

__all__ = ["FIRE_AT_ENV", "TIER_TIMEOUT_ENV", "DEFAULT_TIER_TIMEOUT_S",
           "TIER_FILE", "AUDIT_SERVICE", "AUDIT_EXIT_REASON",
           "NewsWeekendJob"]

FIRE_AT_ENV = "MAINTAINER_NEWS_WEEKEND_AT"
TIER_TIMEOUT_ENV = "MAINTAINER_NEWS_WEEKEND_TIER_TIMEOUT_S"
# The build is bounded asks over stored rows (no crawls) — minutes in
# the healthy case; 2h leaves room for a slow search provider and the
# request-id backfill. A weekend night holds nothing after it.
DEFAULT_TIER_TIMEOUT_S = 2 * 3600.0

# The tier file this job drives (scripts/orchestration/<stem>.json).
TIER_FILE = "news_weekend"

AUDIT_SERVICE = "server_cluster.maintainer.news_weekend"
AUDIT_EXIT_REASON = "news weekend tier"


class NewsWeekendJob(SaturdayTierJob):
    """The Saturday-night news weekly task — drive the
    ``news_weekend`` tier file (the weekend news + QA impact check)
    through the monitor area's orchestration runner and poll the run to
    its exit."""

    name = "news_weekend"
    description = ("Saturday 20:00 (China time) news weekly task — the "
                   "weekend MODE of the news-and-AI-daily feature, "
                   "handed over from strategy_weekend: drives "
                   "scripts/orchestration/news_weekend.json through the "
                   "monitor area's /orchestration runner (arrange+"
                   "force — the job is the cadence) and polls the run "
                   "to its exit under a 2h wait cap. The single step "
                   "(builds.text.weekend_impact) checks what the week's "
                   "accumulated news and QA could have impact on the "
                   "financial market (llm.llm_qa category "
                   "'weekend_impact'; stored rows only — no crawls). "
                   "Non-Saturday fires skip (force bypasses); a missed "
                   "Saturday converges on the next one (the build plans "
                   "the previous weekend grain too).")

    tier_file = TIER_FILE
    fire_at_env = FIRE_AT_ENV
    tier_timeout_env = TIER_TIMEOUT_ENV
    default_fire_at = DEFAULT_FIRE_AT
    default_tier_timeout_s = DEFAULT_TIER_TIMEOUT_S
    label = "news weekend"
    audit_service = AUDIT_SERVICE
    audit_reason = AUDIT_EXIT_REASON
    # The non-daily lane (2026-12-11): a weekly tier never sits in
    # front of a daily job in the orchestration lane.
    lane = "non_daily"
