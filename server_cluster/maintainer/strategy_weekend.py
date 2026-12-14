"""server_cluster.maintainer.strategy_weekend — the Saturday-night
STRATEGY weekly task: the weekend catch-up strategy run.

User-directed 2026-12-01 ("set up a strategy weekly run task to
Saturday night to run model train then run full strategy"); SIMPLIFIED
2026-12-10 (user-directed "do param set removal and clean up as above
study"): the weekly Train Model step and its conditional --force gate
(``strategy.weekend_run``, removed with the package) are GONE — the
trainer is off every tier (the 2026-11-19 train gate rejected every
weekly study since it landed, and the 2026-12-10 removal study
re-measured the funnel winner collapsing on the untouched holdout
while the untrained default beat every selection method there). Train
Model is UI-triggered only and trains the convolution kernels; the
production default is the NEUTRAL kernel (the naive gate — every
family 1.0, history off — the
equal blend) and the tier is ONE step.

The job drives ``scripts/orchestration/strategy_weekend.json`` — the
scope is always passed as tier ARGS, never coded:

  step 1 — ``strategy.singleton_trading``: the plain INCREMENTAL
           missing-date run over the index universe on strategy_daily
           step 1's own family list (that tier is the single source) —
           the weekend catch-up for Friday's late-arriving bars, so
           Monday's nightly starts current.

It replaces the weekly task's ride on the nightly chain (the former
``strategy_weekly`` tier, 2026-11-27): that cadence was the arranger's
calendar rule — due again 7 calendar days after the trainer's last
normal exit — so its weekday floated with every manual Train Model, and
the trading-day-only chain could never reach a Saturday. The cadence is
now THIS job: every Saturday night, by construction (a
:class:`~server_cluster.maintainer.weekend_tier.SaturdayTierJob` — the
gate, the fire-group ordering and the tier drive live there).

FIRE-GROUP ORDER: the 20:00 Asia/Shanghai weekend group, registered
AFTER ``weekend_downloads`` — the serial scheduler thread hands over
from the SSE PE crawl (a later fire time of its own would be MISSED
whenever the crawl was still polling; see the base module).
Non-Saturday fires skip (force bypasses); a missed Saturday fire is
covered by the next Saturday.

``MAINTAINER_STRATEGY_WEEKEND_AT`` (env, ``HH:MM`` China time)
overrides the fire time for testing — keep it in the 20:00 group for
the hand-over (an earlier time runs the task BEFORE the crawl, a later
one is missed when the crawl overruns it);
``MAINTAINER_STRATEGY_WEEKEND_TIER_TIMEOUT_S`` (env, seconds) the wait
cap.
"""
from __future__ import annotations

from server_cluster.maintainer.weekend_tier import (
    DEFAULT_FIRE_AT, SaturdayTierJob)

__all__ = ["FIRE_AT_ENV", "TIER_TIMEOUT_ENV", "DEFAULT_TIER_TIMEOUT_S",
           "TIER_FILE", "AUDIT_SERVICE", "AUDIT_EXIT_REASON",
           "StrategyWeekendJob"]

FIRE_AT_ENV = "MAINTAINER_STRATEGY_WEEKEND_AT"
TIER_TIMEOUT_ENV = "MAINTAINER_STRATEGY_WEEKEND_TIER_TIMEOUT_S"
# The incremental universe run is ~45 s when everything is current and
# ~41 min on a cold first pass (2026-11-28 measurements); 6h leaves room
# for GPU contention retries and a priority hold inside the one pass —
# a weekend night holds nothing after it.
DEFAULT_TIER_TIMEOUT_S = 6 * 3600.0

# The tier file this job drives (scripts/orchestration/<stem>.json).
TIER_FILE = "strategy_weekend"

AUDIT_SERVICE = "server_cluster.maintainer.strategy_weekend"
AUDIT_EXIT_REASON = "strategy weekend tier"


class StrategyWeekendJob(SaturdayTierJob):
    """The Saturday-night strategy weekly task — drive the
    ``strategy_weekend`` tier file (the weekend catch-up strategy run;
    the Train Model step was removed 2026-12-10 — the trainer is
    UI-triggered only) through the monitor area's orchestration runner
    and poll it to its exit."""

    name = "strategy_weekend"
    description = ("Saturday 20:00 (China time) strategy weekly task, "
                   "handed over from weekend_downloads: drives "
                   "scripts/orchestration/strategy_weekend.json through "
                   "the monitor area's /orchestration runner (arrange+"
                   "force — the job is the cadence) and polls the run "
                   "to its exit under a 6h wait cap. The single step is "
                   "the plain incremental missing-date run over the "
                   "index universe on strategy_daily's own family list "
                   "(the weekend catch-up for Friday's late bars). The "
                   "former weekly Train Model + conditional --force "
                   "gate were removed 2026-12-10 (the trainer is "
                   "UI-triggered only; production runs the naive "
                   "kernel set). Non-Saturday fires skip (force "
                   "bypasses); a missed Saturday is covered by the "
                   "next one.")

    tier_file = TIER_FILE
    fire_at_env = FIRE_AT_ENV
    tier_timeout_env = TIER_TIMEOUT_ENV
    default_fire_at = DEFAULT_FIRE_AT
    default_tier_timeout_s = DEFAULT_TIER_TIMEOUT_S
    label = "strategy weekend"
    audit_service = AUDIT_SERVICE
    audit_reason = AUDIT_EXIT_REASON
    # The non-daily lane (2026-12-11): a weekly tier never sits in
    # front of a daily job in the orchestration lane.
    lane = "non_daily"
