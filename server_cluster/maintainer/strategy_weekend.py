"""server_cluster.maintainer.strategy_weekend — the Saturday-night
STRATEGY weekly task: the weekly Train Model, then the FULL strategy
run.

User-directed 2026-12-01 ("set up a strategy weekly run task to
Saturday night to run model train then run full strategy"). It
replaces the weekly Train Model's ride on the nightly chain (the
former ``strategy_weekly`` tier, 2026-11-27): that cadence was the
arranger's calendar rule — due again 7 calendar days after the
trainer's last normal exit — so its weekday floated with every manual
Train Model, and the trading-day-only chain could never reach a
Saturday. The cadence is now THIS job: every Saturday night, by
construction (a :class:`~server_cluster.maintainer.weekend_tier.
SaturdayTierJob` — the gate, the fire-group ordering and the tier
drive live there).

The job drives ``scripts/orchestration/strategy_weekend.json`` — the
scope is always passed as tier ARGS, never coded:

  step 1 — ``strategy.factors_and_algos._optm_engine``: the nested
           trainer on strategy_daily step 1's own family list (the
           trained algo_configs row lands under the SAME ``portfolio:``
           key the next nightly run loads). ``--no-run``: the
           trainer's own trailing run of the trained codes is
           redundant here — step 2 covers them.
  step 2 — ``strategy.weekend_run``: the conditional run — FULL
           (``--force``) over the index universe on the same family
           list ONLY when the step-1 study shipped a trained config
           dated today (the gate reads the trained-config provenance of
           the scope's first code, the row the child run loads);
           otherwise the plain incremental run (the nightly job's
           default — under a shipped retrain the incremental planner
           would start new runs for every code anyway). Ordered after
           step 1 (``after``) and run whatever its exit code.

FIRE-GROUP ORDER: the 20:00 Asia/Shanghai weekend group, registered
AFTER ``weekend_downloads`` — the serial scheduler thread hands over
from the SSE PE crawl to the trainer (a later fire time of its own
would be MISSED whenever the crawl was still polling; see the base
module). Non-Saturday fires skip (force bypasses); a missed Saturday
fire is covered by the next Saturday — the nightly strategy_daily keeps
the universe on the live config meanwhile. The trainer's own
service_config ``freq: weekly`` is bypassed by the arrange+force post
(the job IS the cadence) but still holds for a manual run of the file.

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
# The 10-code MIXED study is ~38 min (2026-11-27) and the full force
# run over the ~523-code universe ~1h (29 min backtests + the writes +
# the risk pass, 2026-11-28 measurements); 6h leaves room for GPU
# contention retries and a priority hold inside the one pass — a
# weekend night holds nothing after it.
DEFAULT_TIER_TIMEOUT_S = 6 * 3600.0

# The tier file this job drives (scripts/orchestration/<stem>.json).
TIER_FILE = "strategy_weekend"

AUDIT_SERVICE = "server_cluster.maintainer.strategy_weekend"
AUDIT_EXIT_REASON = "strategy weekend tier"


class StrategyWeekendJob(SaturdayTierJob):
    """The Saturday-night strategy weekly task — drive the
    ``strategy_weekend`` tier file (the weekly Train Model, then the
    full strategy run) through the monitor area's orchestration runner
    and poll it to its exit."""

    name = "strategy_weekend"
    description = ("Saturday 20:00 (China time) strategy weekly task, "
                   "handed over from weekend_downloads: drives "
                   "scripts/orchestration/strategy_weekend.json through "
                   "the monitor area's /orchestration runner (arrange+"
                   "force — the job is the cadence) and polls the run "
                   "to its exit under a 6h wait cap. Step 1 re-fits the "
                   "nightly portfolio's model (Train Model on "
                   "strategy_daily's own family list), step 2 the "
                   "conditional strategy run (strategy.weekend_run): "
                   "FULL --force over the index universe only when the "
                   "training shipped a trained config dated today, "
                   "else the incremental run — every code carries the "
                   "retrained model the same night either way. "
                   "Non-Saturday fires skip (force bypasses); a "
                   "missed Saturday is covered by the next one.")

    tier_file = TIER_FILE
    fire_at_env = FIRE_AT_ENV
    tier_timeout_env = TIER_TIMEOUT_ENV
    default_fire_at = DEFAULT_FIRE_AT
    default_tier_timeout_s = DEFAULT_TIER_TIMEOUT_S
    label = "strategy weekend"
    audit_service = AUDIT_SERVICE
    audit_reason = AUDIT_EXIT_REASON
