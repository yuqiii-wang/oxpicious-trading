"""server_cluster.maintainer.non_daily_tiers — the nightly NON-DAILY
tiers pass.

User-directed 2026-12-11 ("non-daily task do not block daily tasks"):
the weekly / monthly / quarterly / semiannual / once downloads, the
cadence builds, the monthly analysis tier and the one-time strategy
tier — :data:`server_cluster.maintainer.pipeline.NON_DAILY_CHAIN` —
left the nightly chain pass. They used to ride INSIDE it, between the
daily builds and the daily news / analysis / strategy tiers: the
2026-12-10 ``downloads_once`` outlived its 6h wait cap at 07:47, the
chain aborted on it, that night's analysis and strategy tiers never
ran, and the 07:00 daily check and the 07:15 backfill waited behind
the chain the whole time.

This job drives them on the scheduler's OWN ``non_daily`` lane:

- it fires with the nightly chain (the same fire time) and WAITS for
  it — ``after_job`` holds the entry while the nightly job is queued
  or running, and :meth:`catch_up_hold` while any chain pass holds the
  pipeline's chain lock (the nightly pass, the 07:15 backfill's force
  pass, a manual chain run) — so the daily tiers always run first;
- it never takes that lock: the daily jobs that wait on it (the daily
  check, the backfill, the next night's chain) are never held by a
  non-daily tier, however long it runs;
- a tier that outlives its wait cap, or whose run the monitor loses
  twice, aborts THIS pass only — the non-daily tiers after it are not
  run (dependents never run on partial inputs), nothing daily is
  touched, the caution names the tier, and the next fire / the
  Saturday 05:00 non-daily backfill / the run button pick the work up
  again (the arrangement keeps a not-yet-successful step due).

No stage gates here (they order the daily stages) and no pass record:
the tiers are incremental and arranged, so a repeated pass re-runs
only what is still due. The tier drive itself is the chain's own
primitive (:meth:`NightlyPipelineJob.drive_tier` — adopt-or-start, the
wait cap, the lost-run recovery). Whole pass trading-day gated like the
chain (``force`` bypasses).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from _common.caution_log import record_service_error
from server_cluster.maintainer.jobs import (JobResult, MaintenanceJob,
                                            MissedFireGuard, PassAudit)
from server_cluster.maintainer.pipeline import (NON_DAILY_CHAIN,
                                                MonitorOrchestrationError,
                                                NightlyPipelineJob,
                                                PipelineRunRequest,
                                                TierOutcome,
                                                trading_day_at)

logger = logging.getLogger(__name__)

AUDIT_SERVICE = "server_cluster.maintainer.non_daily_tiers"
AUDIT_EXIT_REASON = "non-daily tiers pass"

# The pass's log / caution prefix on the shared tier drive (the chain's
# own reads "nightly pipeline") — the two passes read apart.
_LOG_LABEL = "non-daily pass"

_CAUTION_SERVICE = "server_cluster.maintainer"


class NonDailyTiersJob(MaintenanceJob):
    """The nightly NON-DAILY tiers — one serial pass over
    :data:`~server_cluster.maintainer.pipeline.NON_DAILY_CHAIN` in the
    scheduler's own ``non_daily`` lane, after the nightly chain's daily
    pass and outside its chain lock."""

    name = "non_daily_tiers"
    audits_self = True
    audit_service = AUDIT_SERVICE
    catch_up_priority = 45
    lane = "non_daily"
    # The pass fires every trading night like the chain it follows (the
    # UI's frequency filter) — most nights every tier is a no-op off its
    # cadence.
    freq = "daily"
    # The same-fire handover: the entry stays held while the nightly
    # chain job is queued or running (the scheduler's cross-lane
    # dependency), so the daily tiers always go first.
    after_job = "nightly_pipeline"
    description = ("Nightly 21:00 (trading-day) NON-DAILY tiers, in "
                   "their own lane after the nightly chain's daily "
                   "pass: downloads_weekly/monthly/quarterly/"
                   "semiannually/once → builds_semiannually/once/monthly "
                   "→ analysis_weekly/monthly → strategy_once, each driven "
                   "through the monitor area's /orchestration runner. "
                   "Never holds the chain lock the daily jobs wait on — "
                   "a non-daily tier can no longer block or abort the "
                   "daily tiers, the daily check or the backfill. "
                   "Non-trading days skip the pass.")

    def __init__(self, pipeline: NightlyPipelineJob) -> None:
        super().__init__()
        self._pipeline = pipeline
        self._request = PipelineRunRequest()
        # The nightly chain's own fire time (env override → its
        # service_config start_time → the default): the pass joins the
        # chain's fire group.
        self.fire_at = pipeline.fire_at

    # ------------------------------------------------------------------
    # the handover hold (the queue's held reason)
    # ------------------------------------------------------------------

    def catch_up_hold(self) -> str | None:
        """Why the pass must not start now: a chain pass running /
        resuming holds the pipeline's chain lock — the daily tiers (or
        the backfill's repair) go first."""
        hold = self._pipeline.catch_up_hold()
        if hold is not None:
            return f"the nightly chain: {hold}"
        return None

    # ------------------------------------------------------------------
    # the pass
    # ------------------------------------------------------------------

    def run(self, request: PipelineRunRequest | None = None) -> JobResult:
        """One pass — the scheduled fire uses the default; a manual run
        may pass ``force`` (the trading-day gate off)."""
        self._request = request or PipelineRunRequest()
        try:
            return super().run()
        finally:
            self._request = PipelineRunRequest()

    def _run(self) -> tuple[list[str], str]:
        started = datetime.now(timezone.utc)
        # The missed-fire tripwire first (best-effort, never fatal).
        MissedFireGuard(AUDIT_SERVICE, self.fire_at, self.name).check()
        if not self._request.force and not trading_day_at(self._for_fire_at):
            detail = (f"non-trading day — pass skipped "
                      f"({len(NON_DAILY_CHAIN)} tier(s) held; force "
                      f"bypasses)")
            logger.info("non-daily tiers: %s", detail)
            PassAudit().record(AUDIT_SERVICE, started, True,
                               AUDIT_EXIT_REASON)
            return [], detail
        outcomes: list[TierOutcome] = []
        aborted: str | None = None
        for index, tier in enumerate(NON_DAILY_CHAIN):
            try:
                outcome = self._pipeline.drive_tier(tier, label=_LOG_LABEL)
            except MonitorOrchestrationError as exc:
                aborted = f"{tier}: {exc}"
                outcome = TierOutcome(
                    file=tier, state="failed",
                    detail=f"pass aborted — {exc}")
                logger.error("non-daily tiers: pass ABORTED at %s", aborted)
            outcomes.append(outcome)
            if aborted is not None:
                # Dependents never run on partial inputs — the rest of
                # THIS pass's tiers only; nothing daily is touched.
                outcomes.extend(
                    TierOutcome(file=rest, state="not_run",
                                detail=f"pass aborted at {aborted}")
                    for rest in NON_DAILY_CHAIN[index + 1:])
                break
        detail = self._summary(outcomes)
        ok = aborted is None and not any(
            o.state == "failed" for o in outcomes)
        PassAudit().record(AUDIT_SERVICE, started, ok, AUDIT_EXIT_REASON)
        log_fn = logger.warning if not ok else logger.info
        log_fn("non-daily tiers pass: %s", detail)
        if aborted is not None:
            self._record_abort_caution(aborted, outcomes)
        if not ok:
            raise RuntimeError(detail)
        return [], detail

    @staticmethod
    def _summary(outcomes: list[TierOutcome]) -> str:
        ok_n = sum(1 for o in outcomes if o.state == "ok")
        failed = [o for o in outcomes if o.state == "failed"]
        not_run = [o.file for o in outcomes if o.state == "not_run"]
        parts = [f"{len(outcomes)} tier(s): {ok_n} ok"]
        if failed:
            parts.append("; failed: " + ", ".join(
                f"{o.file} ({o.failed_steps} step(s))" for o in failed))
        if not_run:
            parts.append("; not run (pass aborted): " + ", ".join(not_run))
        return "".join(parts)

    @staticmethod
    def _record_abort_caution(aborted: str,
                              outcomes: list[TierOutcome]) -> None:
        """The pass's abort on the caution trail (monitor.caution_log,
        the Cautions tab) — the in-memory JobResult is wiped on restart.
        Says plainly that nothing daily was held: the pass runs on its
        own lane, outside the chain lock."""
        record_service_error(
            f"non-daily tiers pass aborted at {aborted} — the non-daily "
            f"tiers after it are not run (nothing daily is held; the "
            f"next fire, the Saturday backfill or the job's run button "
            f"resumes)",
            dedupe_key="non-daily-tiers:abort",
            detail={
                "aborted": aborted,
                "outcomes": [
                    {"tier": o.file, "state": o.state, "detail": o.detail}
                    for o in outcomes],
            },
            service=_CAUTION_SERVICE, severity="warning")
