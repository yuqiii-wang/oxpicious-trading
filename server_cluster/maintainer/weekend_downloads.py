"""server_cluster.maintainer.weekend_downloads — the Saturday-night
weekend downloads fire.

The first of the two Saturday tier jobs
(:class:`~server_cluster.maintainer.weekend_tier.SaturdayTierJob` — the
cadence, the fire-group ordering and the tier drive live there). A
missed fire is not caught up (the scheduler rule); the next Saturday
covers it, and the monitor area's Saturday 05:00 non-daily backfill is
the mid-week-gap catch-up for genuinely stale data (the pe service's
``db_source_freshness`` check, ``max_age_days`` 9).

The job drives ``scripts/orchestration/downloads_weekend.json``. The
tier's steps carry their own in-module gates (``WEEKLY_GATE_DAYS`` +
today-is-Saturday in ``downloads.stock.sse.pe``), so an off-cadence
manual run of the file stays a no-op.

A THROTTLED pass is the one non-Saturday drive: the step exits
``source throttled`` when its requests repeatedly failed the
over-requesting way (429 / 400 / 403 — the T+1 rule,
``_common/throttle_backoff``), and the next day's fire re-drives the
tier for the outstanding T+1 start (``SaturdayTierJob``) instead of
leaving the crawl a week behind.

``MAINTAINER_WEEKEND_DOWNLOADS_AT`` (env, ``HH:MM`` China time)
overrides the fire time for testing;
``MAINTAINER_WEEKEND_TIER_TIMEOUT_S`` (env, seconds) the wait cap.
"""
from __future__ import annotations

from server_cluster.maintainer.weekend_tier import (
    DEFAULT_FIRE_AT, SaturdayTierJob)

__all__ = ["DEFAULT_FIRE_AT", "FIRE_AT_ENV", "TIER_TIMEOUT_ENV",
           "DEFAULT_TIER_TIMEOUT_S", "TIER_FILE", "AUDIT_SERVICE",
           "AUDIT_EXIT_REASON", "WeekendDownloadsJob"]

FIRE_AT_ENV = "MAINTAINER_WEEKEND_DOWNLOADS_AT"
TIER_TIMEOUT_ENV = "MAINTAINER_WEEKEND_TIER_TIMEOUT_S"
# The SSE stock PE anchor crawl covers the important SSE stocks (rank 0-1
# heavyweights plus all 沪深300 + 科创50 .SS constituents, ~238 codes; the
# anti-bot pacing dominates); 8h is the generous cap so initial historical
# catch-up runs for newly added constituents never time out prematurely.
DEFAULT_TIER_TIMEOUT_S = 8 * 3600.0

# The tier file this job drives (scripts/orchestration/<stem>.json).
TIER_FILE = "downloads_weekend"

AUDIT_SERVICE = "server_cluster.maintainer.weekend_downloads"
AUDIT_EXIT_REASON = "weekend downloads tier"


class WeekendDownloadsJob(SaturdayTierJob):
    """The Saturday-night weekend downloads — drive the
    ``downloads_weekend`` tier file through the monitor area's
    orchestration runner and poll it to its exit."""

    name = "weekend_downloads"
    description = ("Saturday 20:00 (China time) weekend downloads: "
                   "drives scripts/orchestration/downloads_weekend.json "
                   "through the monitor area's /orchestration runner "
                   "(arrange+force — the job is the cadence; the steps' "
                   "own weekly gates keep off-cadence manual runs "
                   "no-ops) and polls the run to its exit under an 8h "
                   "wait cap. Non-Saturday fires skip (force bypasses) "
                   "unless a step is due its T+1 start after a "
                   "source-throttled run (429/400/403), which the next "
                   "day's fire re-drives; missed fires are covered by "
                   "the next Saturday (the 05:00 non-daily backfill "
                   "catches a genuinely stale sweep mid-week).")

    tier_file = TIER_FILE
    fire_at_env = FIRE_AT_ENV
    tier_timeout_env = TIER_TIMEOUT_ENV
    default_fire_at = DEFAULT_FIRE_AT
    default_tier_timeout_s = DEFAULT_TIER_TIMEOUT_S
    label = "weekend downloads"
    audit_service = AUDIT_SERVICE
    audit_reason = AUDIT_EXIT_REASON
    # The non-daily lane (2026-12-11): a weekly tier never sits in
    # front of a daily job in the orchestration lane.
    lane = "non_daily"
