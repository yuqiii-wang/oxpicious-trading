"""server_cluster.monitor.orchestration — the tier runner + router.

The server-side shape of ``scripts/run_steps.sh``: one orchestration
file's steps run through the monitor area's PER-SOURCE SCHEDULE, each
SUBMITTED TO ITS OWNING AREA SERVER over HTTP (:mod:`.step_router` — the
2026-11-21 scope-ownership unification: whoever configures a child also
spawns it, so a step's child is parented by its own area's registry and
adopted by that area after ITS restart) and POLLED to completion there.
Step failures are counted, never fatal to the tier (run_steps.sh
semantics: monitoring is alert-only; a failed step just marks the tier
failed). The runner's states live in memory (one server, in-flight
tiers only — the durable run trail is each owning server's registry +
each step's own service_audit rows). There is NO in-process submit
fallback: an unroutable area fails the step, and an unreachable one is
retried through its restart window for ``_AREA_UNREACHABLE_CAP_S``
before the step fails — the same semantics as a lost run (a resident
staleness restart is a first-class event, never a tier killer).

PER-SOURCE SCHEDULE (:class:`.step_schedule.StepSchedule` — the
2026-11-28 replacement of the consecutive diff-src-parallel waves): a
step starts as soon as (1) its ``after`` dependencies have exited, (2)
its ``not_before`` publish gate has passed and (3) its ``src_host`` —
the host group of its query destination — is free. No two in-flight
steps of a run share a host (their anti-bot pacing stays serial), and a
step WITHOUT ``src_host`` takes the serial slot: it runs alone, nothing
beside it (the escape hatch for must-stay-serial steps — every
non-download tier is all-serial, so its steps run one at a time in
step order exactly as before). File position only breaks ties among the
steps admissible at the same moment, so a slow step on one host never
idles the others — the whole former wave barrier is gone (2026-11-28: a
2h40 news crawl held nine steps on nine idle hosts behind it). The
concurrent-children cap (``ORCHESTRATION_MAX_WAVE_WIDTH``, default 8 —
the former wave width, kept as the RAM / DB-write bound) bounds the
run. The publish gates exist because sources publish after the 16:00
fire — the SSE options EOD snapshot (~16:29) and the CSIndex sweep
(``EOD_EXPECT_HOUR`` 17:00) hold for them explicitly instead of by
accident of step order; a gate is honored only within
``ORCHESTRATION_NOT_BEFORE_REACH_S`` ahead of now, so the 07:15
back-fill and midday manual runs never park on it. Resource-retry
steps re-enter the SAME schedule (a retried step waits for its host
again). The registry dedupe, per-service max_parallel claims and
single-instance file locks all still apply per step.

ARRANGEMENT (the maintainer-arranged run path): a run posted with
``arrange`` first upserts the tier's verdicts through the area's
OrchestrationArranger (server_cluster/monitor/arrangement.py — each
step's DATA pre-check where one is declared: the latest closed sessions
absent from its data table and whether their source csv is staged,
server_cluster/monitor/pre_check.py; else the Shanghai-calendar rule
over the service_config ``freq`` and the last successful exit) and
then SKIPS the not-due steps (state ``skipped_not_due``, never
spawned) instead of relying on each step's in-module cadence guard to
no-op — the maintainer's nightly chain arranges what to run, the
Monitor UI's Orchestration page shows the arrangement. ``force``
records the arrangement but runs every step.

priority give-way (priority rank + SAME-SRC): the per-source schedule
above is per FILE — two concurrently-running files (the nightly chain
and a manual run, the chain and the /non-daily backfill drive) can
still contend for the machine and the query destinations. The runner
is the PRIORITY BOARD: every step carries its service's priority (the
service_config tree's ``priority`` —
:func:`_common.service_heartbeat.priority_for`: the downloads domain
outranks every non-download regardless of cadence, and within a domain
the more frequent the cadence the higher), and a step gives way when
another run's in-flight child either outranks it STRICTLY or claims
the SAME src_host — the rank alone cannot order the equal-rank case
(the /non-daily drive's re-run of one csindex module against the
chain's another). A blocked step holds back before its submit (its
slot stays reserved, so a same-host later step cannot overtake it);
one blocked MID-RUN is stopped (POST /jobs/{tag}/stop at the OWNING
server) until the blocker finishes, then resumed as a fresh child of
the same module — the tasks' incremental guards pick up where the stop
left off. The /non-daily drive's running re-runs sit ON the board
(:meth:`OrchestrationRunner.register_claim` / ``release_claim``), so
both surfaces hold back / stop-resume symmetrically. Equal-priority,
different-src claims never give way to each other (same-rank runs stay
concurrent, as before).

GPU headroom: every pipeline's resource pre-check
(:mod:`_common.pre_check`) needs 8 GiB free VRAM, and the local-model
host keeps a model on the GPU for 600 s after its last use — a
Jev-using step (builds.text's digestions) or a host restart's warm-up
leaves it there, with its generation cache, right across the start of
the next tier, and every GPU step then fails its pre-check (exit
_EXIT_RESOURCE) together with its single immediate retry
(analysis_daily, 2026-11-26 21:14 and 2026-11-27 11:12). So the runner
asks the host to offload its LOADED models to disk
(:meth:`OrchestrationRunner._reclaim_model_vram`) before a tier starts
and again before its resource-retry pass. No tier declares that it
needs the GPU, so it runs before every tier and is the host's own no-op
when nothing is loaded. Best effort: a host that is down or slow is
logged and the tier runs on.

Resource retry queue: a step whose child fails its resource pre-check
is QUEUED, not failed — its state becomes ``queued_resource`` and the
tier stays ``running`` while the runner waits, then tries the step again
(a step the chain needs must not be dropped because the host is busy).
The pace follows the resource, read off the child's exit code
(:mod:`_common.pre_check`): RAM short (exit ``_EXIT_RESOURCE_RAM``)
frees only as other processes exit, so the next try waits the retry
delay (10 minutes); VRAM short (exit ``_EXIT_RESOURCE``) frees in
seconds once the host offloads, so a step's FIRST VRAM deferral is
tried at once after the reclaim (the single immediate retry this runner
used to do); every repeat deferral waits the delay. Past the retry cap
the step counts as a plain failure. Delay and cap are env-overridable.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request

from .data_definitions import (
    OrchestrationInFlightResponse, OrchestrationInFlightRun,
    OrchestrationPlan, OrchestrationRunAccepted, OrchestrationRunRequest,
    OrchestrationRunStatus, OrchestrationStep, OrchestrationStepStatus,
)

# The caution trail (monitor.caution_log, the Monitor UI's Cautions tab):
# a step failure is counted in the tier state (in-memory only) AND logged
# as a caution row so it stays queryable after the server restarts.
from _common.caution_log import record_service_error

# Transport-vs-HTTP discrimination for the submit retry: an
# InternalRequestError with status_code None is transport-level trouble
# (unreachable host / timeout — the owning area is RESTARTING), anything
# else is a live server's definite answer.
from _common.internal_request import InternalRequestError

# The step's give-way rank — the service_config tree's ``priority``
# (downloads domain +100 over the freq rank; higher = wins conflicts).
from _common.service_heartbeat import priority_for

from .step_router import OwningStepsClient, StepRoute, StepRouter, \
    UnroutedModuleError
from .step_schedule import (CHINA_TZ, StepSchedule, parse_after,
                            parse_not_before)

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
ORCHESTRATION_DIR = _REPO_ROOT / "scripts" / "orchestration"

# Poll cadence for a step's completion (the registry sweep's cadence is
# 5s; 2s keeps tier runs responsive without spinning).
_STEP_POLL_S = 2.0

# Concurrent-children cap of one tier run — at most this many child
# processes in flight whatever their hosts (RAM / DB-write load bound).
# The former diff-src-parallel WAVE width, renamed with the per-source
# schedule (2026-11-28); the env name is kept for operators who set it.
# Env-overridable.
_WIDTH_CAP_ENV = "ORCHESTRATION_MAX_WAVE_WIDTH"
_DEFAULT_WIDTH_CAP = 8

# Cap on waiting out a stopped (give-way) child's exit — SIGTERM grace
# then SIGKILL bounds the child itself; the cap only guards against a
# stalled registry sweep. Generous, and never reached in practice.
_YIELD_EXIT_CAP_S = 300.0

# How long an owning server may stay unreachable during the status
# poll before its in-flight steps are failed "like a lost run" (the
# marks failed; /pipeline/finish remains the recovery). Bounds the poll
# loop against an area server that died mid-tier — the children
# themselves are detached and survive (their own registries track them).
_AREA_UNREACHABLE_CAP_S = 120.0

# How long to wait for the local-model host's offload-all-to-disk
# (dropping the weights takes under a second). A host that is down or
# slower is skipped and the tier runs on exactly as before the reclaim
# existed.
_VRAM_RECLAIM_TIMEOUT_S = 30.0

# The resource retry queue's pace. A step whose pre-check failed on
# system RAM (exit _EXIT_RESOURCE_RAM) is tried again after this many
# seconds — RAM frees only as other processes exit — and so is every
# repeat deferral, whatever the resource. Env-overridable.
_RESOURCE_RETRY_DELAY_ENV = "ORCHESTRATION_RESOURCE_RETRY_DELAY_S"
_DEFAULT_RESOURCE_RETRY_DELAY_S = 600.0

# Retries AFTER a step's original attempt; past it the step counts as a
# plain failure. 1 = the single end-of-tier retry this runner used to
# do; 0 = none. Env-overridable.
_RESOURCE_RETRY_MAX_ENV = "ORCHESTRATION_RESOURCE_RETRY_MAX"
_DEFAULT_RESOURCE_RETRY_MAX = 5

# The queue's wait sleeps in slices of at most this. Nothing interrupts
# the runner thread (a monitor restart drops the run and the maintainer
# re-drives the tier), so one long sleep would do — short slices only
# keep the wait bounded per call.
_QUEUE_WAIT_SLICE_S = 30.0

# Child exit-code contracts (frozen; canonical definitions in
# _common.service_heartbeat.EXIT_ALREADY_RUNNING and
# _common.pre_check.EXIT_RESOURCE / EXIT_RESOURCE_RAM — mirrored here to
# keep pandas out of this module's import graph):
#   EXIT_ALREADY_RUNNING — the child refused itself via the heartbeat's
#     max_parallel / parallel-services guard: the work IS proceeding in
#     the surviving run (a re-started tier racing its own detached
#     children, 2026-11-20 downloads_quarterly) — count the step OK.
#   EXIT_RESOURCE — the child's resource pre-check failed on GPU VRAM
#     (starved by a finishing sibling / the model host): queue the step
#     for a retry — at once the first time (the reclaim frees it),
#     after the delay on a repeat.
#   EXIT_RESOURCE_RAM — the pre-check failed on system RAM (total or
#     available below the floor): queue the step for a retry after the
#     delay — RAM frees only as other processes exit.
_EXIT_ALREADY_RUNNING = 10
_EXIT_RESOURCE = 11
_EXIT_RESOURCE_RAM = 12
_RESOURCE_EXIT_CODES = (_EXIT_RESOURCE, _EXIT_RESOURCE_RAM)

# Step states in which a step has LEFT its run for good (exited — done
# or failed — or was never going to spawn). Every other state (pending,
# waiting_priority, running, queued_resource) still holds the step, so
# a task-level run naming it overlaps the run that holds it
# (OrchestrationRunner.start).
_LEFT_RUN = frozenset({"done", "failed", "skipped_not_due"})


@dataclass(frozen=True)
class PriorityBoard:
    """One snapshot of the give-way board (:meth:`OrchestrationRunner.
    priority_claims`). ``claims`` maps priority -> claimant labels —
    the STRICTLY-higher test; ``src_claims`` maps src_host -> claimant
    labels — the SAME-SRC test (a host group no other run's in-flight
    child may share)."""
    claims: dict[int, list[str]] = field(default_factory=dict)
    src_claims: dict[str, list[str]] = field(default_factory=dict)


def _width_cap() -> int:
    raw = os.environ.get(_WIDTH_CAP_ENV)
    if raw is None:
        return _DEFAULT_WIDTH_CAP
    try:
        cap = int(raw)
    except ValueError:
        logger.warning("%s=%r unreadable — using %d",
                       _WIDTH_CAP_ENV, raw, _DEFAULT_WIDTH_CAP)
        return _DEFAULT_WIDTH_CAP
    return cap if cap >= 1 else _DEFAULT_WIDTH_CAP


def _resource_retry_delay_s() -> float:
    raw = os.environ.get(_RESOURCE_RETRY_DELAY_ENV)
    if raw is None:
        return _DEFAULT_RESOURCE_RETRY_DELAY_S
    try:
        delay = float(raw)
    except ValueError:
        logger.warning("%s=%r unreadable — using %.0f",
                       _RESOURCE_RETRY_DELAY_ENV, raw,
                       _DEFAULT_RESOURCE_RETRY_DELAY_S)
        return _DEFAULT_RESOURCE_RETRY_DELAY_S
    return max(0.0, delay)


def _resource_retry_max() -> int:
    raw = os.environ.get(_RESOURCE_RETRY_MAX_ENV)
    if raw is None:
        return _DEFAULT_RESOURCE_RETRY_MAX
    try:
        cap = int(raw)
    except ValueError:
        logger.warning("%s=%r unreadable — using %d",
                       _RESOURCE_RETRY_MAX_ENV, raw,
                       _DEFAULT_RESOURCE_RETRY_MAX)
        return _DEFAULT_RESOURCE_RETRY_MAX
    return max(0, cap)


@dataclass(frozen=True)
class QueuedStep:
    """One parked step of the resource retry queue."""
    step: OrchestrationStep
    exit_code: int   # the child's last resource exit code
    retries: int     # retries consumed so far (the original attempt excluded)
    due_at: float    # time.monotonic() of the next try


class ResourceRetryQueue:
    """Steps whose resource pre-check failed, parked for a timed retry.

    A queued step is NOT a failure: the tier stays ``running`` and the
    step sits in the ``queued_resource`` state until a try passes or its
    retries are used up. The pace follows the resource (the child's exit
    code — _common.pre_check): RAM short frees only as other processes
    exit, so its next try waits the full retry delay; VRAM short frees
    in seconds once the model host offloads, so a step's FIRST VRAM
    deferral is due at once (the runner's reclaim runs right before it
    — the single immediate retry this runner used to do); every repeat
    deferral waits the delay, whatever the code.
    """

    def __init__(self, runner: "OrchestrationRunner", tag: str,
                 file: str) -> None:
        self._runner = runner
        self._tag = tag
        self._file = file
        # step num -> entry; popped when its try is due. The retry count
        # outlives the entry — it is what caps the step's retries.
        self._entries: dict[str, QueuedStep] = {}
        self._retries: dict[str, int] = {}

    def __bool__(self) -> bool:
        return bool(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def defer(self, step: OrchestrationStep, exit_code: int) -> bool:
        """Park ``step`` whose child exited a resource code. False when
        its retries are used up — the caller then counts the plain
        failure (the generic exit branch of the schedule loop)."""
        retries = self._retries.get(step.num, 0)
        limit = _resource_retry_max()
        if retries >= limit:
            logger.warning(
                "orchestration %s step %s (%s): resource pre-check failed "
                "(exit %d) after %d retr(y/ies) — FAILED",
                self._file, step.num, step.script, exit_code, retries)
            return False
        # First VRAM deferral: due now. RAM short, and every repeat: wait.
        wait_s = (0.0 if exit_code == _EXIT_RESOURCE and retries == 0
                  else _resource_retry_delay_s())
        due_at = time.monotonic() + wait_s
        self._retries[step.num] = retries + 1
        self._entries[step.num] = QueuedStep(
            step=step, exit_code=exit_code, retries=retries + 1,
            due_at=due_at)
        with self._runner._lock:
            self._runner._runs[self._tag]["steps"][step.num].update(
                state="queued_resource", exit_code=exit_code,
                retry_at=time.time() + wait_s)
        logger.warning(
            "orchestration %s step %s (%s): resource pre-check failed "
            "(exit %d) — queued, retry %d/%d in %.0fs",
            self._file, step.num, step.script, exit_code, retries + 1,
            limit, wait_s)
        return True

    def wait_s(self) -> float:
        """Seconds until the earliest parked try is due (0 = due now)."""
        if not self._entries:
            return 0.0
        return max(0.0, min(e.due_at for e in self._entries.values())
                   - time.monotonic())

    def labels(self) -> str:
        """The parked steps' module names, in step order."""
        return " ".join(self._entries[num].step.script for num in
                        sorted(self._entries, key=lambda n: int(n)))

    def scripts(self) -> set[str]:
        """The parked steps' scripts — what a still-waiting step may
        depend on through ``after`` (the schedule tells a RETRY-queued
        dependency from one merely waiting for its publish gate)."""
        return {entry.step.script for entry in self._entries.values()}

    def pop_due(self) -> list[OrchestrationStep]:
        """Every step whose try is due, in step order, dropped from the
        queue (they re-enter the per-source schedule, so two same-host
        steps never retry concurrently)."""
        now = time.monotonic()
        due = [num for num, entry in self._entries.items()
               if entry.due_at <= now]
        steps = [self._entries[num].step
                 for num in sorted(due, key=lambda n: int(n))]
        for num in due:
            del self._entries[num]
        return steps


class OrchestrationRunner:
    """One in-flight tier run per tag (thread-safe; the router resolves
    the instance off app.state).

    Step execution rides the OWNING servers: ``self._router`` maps a
    step's module to its area, ``self._steps`` submits/polls/stops it
    there over HTTP. No run-registry handle of this server's own is
    kept — a monitor-area step routes back to this server's /jobs
    router like any other area's."""
    _steps = OwningStepsClient()

    def __init__(self, step_router: StepRouter | None = None) -> None:
        self._router = step_router or StepRouter()
        self._lock = threading.Lock()
        self._runs: dict[str, dict] = {}
        # Registered EXTERNAL claims (the /non-daily drive's running
        # re-runs; tag -> {priority, src_host, label}) — the board's
        # view of children this runner did not spawn, so same-src and
        # strictly-higher give-way work across the two surfaces.
        self._external_claims: dict[str, dict] = {}
        # base_url → first unreachable-monotonic-ts during ONE pass's
        # polling (cleared on the first successful fetch from that area).
        self._area_unreachable_since: dict[str, float] = {}

    # ------------------------------------------------------------------
    # plan
    # ------------------------------------------------------------------

    @staticmethod
    def plan(file: str) -> OrchestrationPlan:
        """One orchestration file's steps (403-safe name: no separators,
        must exist)."""
        if not file or "/" in file or "\\" in file or ".." in file:
            raise HTTPException(
                status_code=422, detail=f"orchestration file {file!r} "
                "must be a bare name under scripts/orchestration/")
        path = ORCHESTRATION_DIR / f"{file}.json"
        if not path.is_file():
            raise HTTPException(
                status_code=404,
                detail=f"no orchestration file at {path}")
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=500,
                detail=f"orchestration file {path} unreadable: {exc}") from exc
        steps = []
        # ``after`` may only name steps of THIS tier file (a single-tier
        # run cannot wait on another tier's) — validated at plan time.
        known = frozenset(
            str(step.get("script")) for step in doc.values()
            if isinstance(step, dict))
        for num in sorted(doc, key=lambda k: int(k)):
            step = doc[num]
            steps.append(OrchestrationStep(
                num=str(num), script=step["script"],
                args=[str(a) for a in step.get("args", [])],
                src_host=step.get("src_host"),
                can_be_parallel=bool(step.get("can_be_parallel")),
                note=step.get("note"),
                priority=priority_for(str(step["script"])),
                after=list(parse_after(step.get("after"), file, str(num),
                                       known)),
                not_before=parse_not_before(step.get("not_before"), file,
                                            str(num))))
        return OrchestrationPlan(file=file, steps=steps)

    # ------------------------------------------------------------------
    # run
    # ------------------------------------------------------------------

    def start(self, file: str,
              skip_services: set[str] | None = None,
              only_services: list[str] | None = None,
              group: str | None = None) -> OrchestrationRunAccepted:
        """Begin one tier run (a second run of the SAME file while one
        is in flight is refused — the steps' own max_parallel claims
        backstop the module-level dedupe). ``skip_services`` is the
        ARRANGEMENT's not-due set (the maintainer-driven run path): the
        listed steps are pre-marked ``skipped_not_due`` and never spawned
        — the run records them without counting them as failures.

        A TASK-level run (``only_services`` non-empty — the dependency-
        driven task driver's, server_cluster/maintainer/task_driver.py)
        holds only the plan's steps of the named services: the file's
        other steps are not part of the run, and the refusal is per
        STEP — 409 only while another in-flight run of the same file
        still holds one of this run's steps (the tier-file-wide refusal
        of a whole-tier run would make one long step veto every other
        task of its tier for hours: the 2026-12-11 re-drive loop, where
        ONE outstanding sweep re-spawned 24 unrelated steps of
        downloads_daily every ten minutes). ``group`` stamps the drive
        group (same-group runs never give way to each other — see
        :meth:`priority_claims`)."""
        plan = self.plan(file)
        skip = skip_services or set()
        only = frozenset(only_services or ())
        steps = [s for s in plan.steps if not only or s.script in only]
        tag = self._new_tag(file, task_level=bool(only))
        with self._lock:
            self._prune_finished_locked()
            if only:
                clash = next(
                    (r for r in self._runs.values()
                     if r["file"] == file and r["state"] == "running"
                     and any(rec["state"] not in _LEFT_RUN
                             and rec["script"] in only
                             for rec in r["steps"].values())),
                    None)
                why = ("already in flight under tag "
                       f"{clash['tag']}" if clash is not None else "")
            else:
                clash = next(
                    (r for r in self._runs.values()
                     if r["file"] == file and r["state"] == "running"),
                    None)
                why = (f"is already running under tag {clash['tag']}"
                       if clash is not None else "")
            if clash is not None:
                raise HTTPException(
                    status_code=409,
                    detail=f"orchestration file {file!r} {why}")
            self._runs[tag] = {
                "tag": tag, "file": file, "state": "running",
                "group": group,
                "scope": "tasks" if only else "tier",
                "steps": {
                    s.num: {"num": s.num, "script": s.script,
                            "src_host": s.src_host,
                            "priority": s.priority,
                            "state": ("skipped_not_due" if s.script in skip
                                      else "pending"),
                            "tag": None, "exit_code": None,
                            "retry_at": None}
                    for s in steps},
            }
        threading.Thread(
            target=self._run_steps, name=f"orchestration-{file}",
            args=(tag, plan, skip, steps), daemon=True).start()
        return OrchestrationRunAccepted(
            tag=tag, file=file, steps=steps)

    # Run-record states in which a step has LEFT its run (exited, or
    # was never going to spawn) — a step in any other state is still
    # held by the run and overlaps a new task-run naming it.
    _TASK_SEQ = 0

    def _new_tag(self, file: str, *, task_level: bool) -> str:
        """The new run's tag. A whole-tier run keeps the historical
        ``orchestration:<file>:<epoch>``; a task-level run appends a
        sequence number — the driver starts several tasks of one tier
        inside the same second, and a tag IS the run's key (a collision
        would overwrite the first run's record under it)."""
        if not task_level:
            return f"orchestration:{file}:{int(time.time())}"
        with self._lock:
            type(self)._TASK_SEQ += 1
            return (f"orchestration:{file}:{int(time.time())}"
                    f":t{type(self)._TASK_SEQ}")

    _FINISHED_RUN_RETAIN_S = 6 * 3600.0

    def _prune_finished_locked(self) -> None:
        """Drop long-finished run records (caller holds ``_lock``). The
        table is in-memory and used to hold a handful of tier runs per
        night; task-level runs add one record per task, so an ended run
        is forgotten after ``_FINISHED_RUN_RETAIN_S`` — its status is
        no longer polled past the driver's own pass."""
        cutoff = time.time() - self._FINISHED_RUN_RETAIN_S
        for tag in [t for t, r in self._runs.items()
                    if r["state"] != "running"
                    and r.get("ended_at", cutoff) < cutoff]:
            del self._runs[tag]

    # ------------------------------------------------------------------
    # GPU headroom
    # ------------------------------------------------------------------

    def _reclaim_model_vram(self, file: str, when: str) -> list[str]:
        """Ask the local-model host to offload its LOADED models to disk
        (``POST /v1/models/offload-all-to-disk`` through the in-repo
        client — out of VRAM and RAM alike; the host has no RAM route,
        so a model's next caller cold-loads once the pipelines are
        done) so the steps about to run find the VRAM their resource
        pre-check needs (the module docstring's GPU headroom).
        ``when`` names the moment in the log. Returns the ids it
        offloaded — empty when nothing was on the GPU or the host could
        not be asked. Best effort by design: never fatal to the tier."""
        try:
            from server_cluster.llm.client import LocalModelHostClient

            answer = LocalModelHostClient(
                read_timeout_s=_VRAM_RECLAIM_TIMEOUT_S).offload_all_to_disk() or {}
            offloaded = [str(status.get("model_id", "?"))
                         for status in answer.get("offloaded", [])]
        except Exception as exc:  # noqa: BLE001 — the tier runs on
            logger.warning(
                "orchestration %s: could not ask the local-model host to "
                "free VRAM %s (%r) — running on", file, when, exc)
            return []
        if offloaded:
            logger.info(
                "orchestration %s: local-model host offloaded %d model(s) "
                "to disk %s, freeing VRAM for the steps: %s", file,
                len(offloaded), when, " ".join(offloaded))
        else:
            logger.debug(
                "orchestration %s: local-model host holds nothing on the "
                "GPU %s", file, when)
        return offloaded

    def _run_steps(self, tag: str, plan: OrchestrationPlan,
                   skip: set[str],
                   steps: list[OrchestrationStep] | None = None) -> None:
        """The runner thread: run the tier's due steps through the
        per-source schedule (:class:`StepSchedule`) — each step starts
        when its ``after`` dependencies have exited, its ``not_before``
        gate has passed and its source host is free — polling the
        in-flight children to their exits (failures counted, never
        fatal). A step whose resource pre-check failed is QUEUED
        (:class:`ResourceRetryQueue`), not failed, and re-enters the
        SAME schedule after the tier body — a first VRAM-short step at
        once, RAM short after the retry delay; only a step that uses up
        its retries counts as failed. Arrangement-skipped steps (state
        ``skipped_not_due`` from the start) never enter the schedule but
        count as exited for ``after``. The model host's loaded weights
        are offloaded to disk (:meth:`_reclaim_model_vram`) before the
        tier and again before its retry pass. ``steps`` narrows the run
        to those plan steps (a task-level run's scope — None = the whole
        plan)."""
        scoped = plan.steps if steps is None else steps
        runnable = [s for s in scoped if s.script not in skip]
        if skip:
            logger.info("orchestration %s: %d step(s) skipped by the "
                        "arrangement (not due): %s", plan.file, len(skip),
                        " ".join(sorted(skip)))
        self._reclaim_model_vram(plan.file, "before the tier")
        # A task-level run carries its steps' ``after`` ordering as already
        # satisfied: the task driver's dependency graph settled those tasks
        # before it started this one (the in-tier ``after`` ordering is the
        # whole-tier run's own concern — left standing here it would hold
        # the task's step forever on a step that is not part of the run).
        pre_exited = set(skip)
        if steps is not None:
            pre_exited.update(dep for s in runnable for dep in s.after)
        schedule = StepSchedule(runnable, skipped=tuple(sorted(pre_exited)),
                                width_cap=_width_cap())
        logger.info("orchestration %s: %d step(s) on the per-source "
                    "schedule (cap %d): %s", plan.file, len(runnable),
                    schedule.width_cap, " ".join(
                        f"{s.num}[{s.src_host or 'serial'}]"
                        + (f"@{s.not_before}" if s.not_before else "")
                        for s in runnable))
        queue = ResourceRetryQueue(self, tag, plan.file)
        failed = self._run_schedule(tag, plan.file, schedule, queue)
        while queue:
            # Hold the tier until the earliest queued try is due (a
            # RAM-short step waits the retry delay; a first VRAM-short
            # one is due at once), then free the GPU before the tries —
            # a step of THIS tier may have put a model back on the GPU
            # (builds.text's digestions).
            self._await_resource_queue(plan.file, queue)
            self._reclaim_model_vram(plan.file, "before the resource retry")
            due = queue.pop_due()
            if not due:
                continue
            # The retried steps re-enter the schedule and wait for their
            # hosts again — two same-host steps can never retry together.
            schedule.requeue(due)
            logger.info("orchestration %s: retrying %d resource-starved "
                        "step(s): %s", plan.file, len(due),
                        " ".join(s.script for s in due))
            failed += self._run_schedule(tag, plan.file, schedule, queue)
        for step in schedule.still_waiting():
            # Defensive: every dependency of a waiting step has left the
            # run by now (the queue is empty), so none can remain.
            failed += self._fail_step(
                tag, plan.file, step, None,
                "never became admissible on the per-source schedule — "
                "a dependency never exited")
        with self._lock:
            self._runs[tag]["state"] = "failed" if failed else "done"
            self._runs[tag]["ended_at"] = time.time()
        logger.info("orchestration %s: %s (%d step(s) failed)",
                    plan.file, "failed" if failed else "ok", failed)

    def _await_resource_queue(self, file: str,
                              queue: ResourceRetryQueue) -> None:
        """Hold the runner thread until the queue's earliest try is due
        (sleeps of at most ``_QUEUE_WAIT_SLICE_S``); a no-op when a try
        is already due."""
        wait_s = queue.wait_s()
        if wait_s <= 0:
            return
        logger.info("orchestration %s: %d step(s) queued on resources "
                    "(%s); retrying in %.0fs (%.1f min)", file, len(queue),
                    queue.labels(), wait_s, wait_s / 60.0)
        deadline = time.monotonic() + wait_s
        while (remaining := deadline - time.monotonic()) > 0:
            time.sleep(min(_QUEUE_WAIT_SLICE_S, remaining))

    def _run_schedule(self, tag: str, file: str,
                      schedule: StepSchedule,
                      queue: ResourceRetryQueue,
                      ) -> int:
        """One pass of the schedule: admit every step that may start
        now, poll the in-flight children to their exits, and return once
        nothing is in flight — every step then either exited or waits on
        a resource retry the caller's retry loop owns (the former
        per-wave poll, over a rolling set).

        The PRIORITY BOARD may hold a step back at its admission (its
        priority is STRICTLY lower than a running step of another run,
        or its src_host is claimed by another run's child): it keeps its
        slot reserved and is submitted once the blocker clears; a
        higher-priority or same-src run arriving MID-RUN STOPS the child
        (registry stop) until it finishes, then resumes it as a fresh
        child of the same module — the tasks' incremental guards pick up
        where the stop left off.

        An exit-_EXIT_ALREADY_RUNNING child counts OK (the work runs in
        the surviving instance); a child exiting a resource code
        (``_RESOURCE_EXIT_CODES``) is parked in ``queue`` — state
        ``queued_resource``, drained by :meth:`_run_steps` after the
        tier body — and counts as a plain failure only once its retries
        are used up. Returns the failed-step count."""
        failed = 0
        pending: dict[str, tuple[OrchestrationStep, StepRoute]] = {}
        # step num -> the blocker a held-back step waits out (its slot
        # stays reserved in the schedule)
        held: dict[str, str] = {}
        yields: dict[str, int] = {}
        # entry_tag → first monotonic ts the OWNING REGISTRY answered
        # ``known: false`` for it (a just-restarted area whose adoption
        # sweep hasn't re-attached the detached child yet) — tolerated
        # for the same _AREA_UNREACHABLE_CAP_S, then failed like a lost
        # run (a dead child's closed audit row is never adopted).
        unknown_since: dict[str, float] = {}
        gated_logged: set[str] = set()
        group = self._group_of(tag)
        while True:
            failed += self._admit(tag, file, schedule, pending, held, group)
            failed += self._resume_held(tag, file, schedule, pending, held,
                                        group)
            if not pending and not held:
                # Nothing in flight: what remains is nothing, a
                # dependency parked in the resource-retry queue (the
                # caller's retry loop owns those), or steps held for a
                # publish gate (this pass waits them out below).
                if not schedule.waiting or schedule.waiting_on(
                        queue.scripts()):
                    break
                retry_due = bool(queue) and queue.wait_s() <= 0
                if not retry_due and schedule.gate_wait(
                        datetime.now(CHINA_TZ)) > 0:
                    self._log_gates(file, schedule, gated_logged)
                else:
                    # No gate ahead — it may have passed while this
                    # iteration was busy submitting — or a retry is due:
                    # admit once more on a fresh clock before handing the
                    # remainder back to the retry loop.
                    failed += self._admit(tag, file, schedule, pending,
                                          held, group)
                    if not pending and not held:
                        break
                    continue
            statuses, unreachable, blipped = self._statuses_for(pending)
            for entry_tag, (step, route) in list(pending.items()):
                if route.base_url in unreachable:
                    # The owning area stayed unreachable past the cap:
                    # the step fails "like a lost run" (the tier marks
                    # failed; /pipeline/finish remains the recovery).
                    # The tracker resets with the abandonment — a LATER
                    # admission starts its own 120s tolerance from scratch
                    # (a stale `since` would fail on the first blip).
                    failed += self._fail_step(
                        tag, file, step, None,
                        f"owning server {route.area} ({route.base_url}) "
                        f"unreachable for {int(_AREA_UNREACHABLE_CAP_S)}s "
                        f"— step abandoned like a lost run")
                    schedule.finish(step)
                    del pending[entry_tag]
                    unknown_since.pop(entry_tag, None)
                    self._area_unreachable_since.pop(route.base_url, None)
                    continue
                if route.base_url in blipped:
                    # The fetch failed THIS tick but the area is still
                    # inside the cap — the step KEEPS PENDING (a healthy
                    # child is never failed by a transient poll failure;
                    # a resident staleness restart is a multi-second
                    # boot window, not a lost child).
                    continue
                status = statuses.get(entry_tag)
                if status is not None and not status.get("known", True):
                    # The fetch SUCCEEDED but the restarted registry
                    # hasn't re-adopted the detached child yet — hold
                    # pending under the same cap, then abandon.
                    since = unknown_since.setdefault(
                        entry_tag, time.monotonic())
                    if time.monotonic() - since < _AREA_UNREACHABLE_CAP_S:
                        continue
                    del pending[entry_tag]
                    unknown_since.pop(entry_tag, None)
                    failed += self._fail_step(
                        tag, file, step, None,
                        f"owning server {route.area} ({route.base_url}) "
                        f"never re-adopted the run after its restart — "
                        f"step abandoned like a lost run")
                    schedule.finish(step)
                    continue
                unknown_since.pop(entry_tag, None)
                if status is not None and status.get("running", True):
                    blocker = self._blocking_claimant(step.priority,
                                                      step.src_host, tag,
                                                      group)
                    if blocker is None:
                        continue
                    yields[step.num] = yields.get(step.num, 0) + 1
                    logger.warning(
                        "orchestration %s step %s (%s, P%d): %s — "
                        "stopping to give way (yield %d)", file,
                        step.num, step.script, step.priority, blocker,
                        yields[step.num])
                    self._stop_at(route, entry_tag, file, step)
                    del pending[entry_tag]
                    if not self._await_run_exit(entry_tag, route):
                        failed += self._fail_step(
                            tag, file, step, None,
                            f"still running after the give-way stop "
                            f"({blocker}) — resume abandoned")
                        schedule.finish(step)
                    else:
                        # Back to the held set with its slot still
                        # reserved: resubmitted once the blocker clears.
                        self._hold_step(
                            tag, file, step.num,
                            f"yielded to higher-priority run ({blocker})")
                        held[step.num] = blocker
                    continue
                code = status.get("exit_code") if status else None
                if code == _EXIT_ALREADY_RUNNING:
                    # The child refused itself (heartbeat max_parallel /
                    # parallel-services guard): the work IS proceeding in
                    # the surviving run — deduped, counted OK, no caution.
                    with self._lock:
                        self._runs[tag]["steps"][step.num].update(
                            state="done", exit_code=code)
                    logger.info("orchestration %s step %s (%s): already "
                                "running under another run (auto-exit %d) "
                                "— deduped, counted OK",
                                file, step.num, step.script, code)
                    schedule.finish(step)
                    del pending[entry_tag]
                    continue
                if (code is not None and code in _RESOURCE_EXIT_CODES
                        and queue.defer(step, code)):
                    # Resource pre-check failed and retries remain: the
                    # step is QUEUED (state queued_resource — the queue
                    # logged the pace), not failed; _run_steps drains the
                    # queue after the tier body. Out of retries, defer()
                    # answered False and the generic branch below counts
                    # the failure.
                    schedule.release(step)
                    del pending[entry_tag]
                    continue
                with self._lock:
                    self._runs[tag]["steps"][step.num].update(
                        state="done" if (code == 0) else "failed",
                        exit_code=code)
                if code != 0:
                    failed += 1
                    logger.warning("orchestration %s step %s (%s) FAILED "
                                   "(exit %s)", file, step.num,
                                   step.script, code)
                    record_service_error(
                        f"orchestration {file} step {step.num} "
                        f"({step.script}) FAILED (exit {code})",
                        dedupe_key=f"exit:{step.script}",
                        detail={"tier": file, "step": step.num,
                                "script": step.script, "exit_code": code},
                        service=step.script,
                    )
                schedule.finish(step)
                del pending[entry_tag]
            if pending or held:
                time.sleep(_STEP_POLL_S)
            else:
                # Only gated steps remain and nothing is in flight: wait
                # for the gate — or for the next due retry, whichever
                # comes first — in bounded slices.
                wait_s = schedule.gate_wait(datetime.now(CHINA_TZ))
                if queue:
                    wait_s = min(wait_s, queue.wait_s())
                time.sleep(max(_STEP_POLL_S, min(_QUEUE_WAIT_SLICE_S,
                                                 wait_s)))
        return failed

    def _admit(self, tag: str, file: str, schedule: StepSchedule,
               pending: dict[str, tuple[OrchestrationStep, StepRoute]],
               held: dict[str, str], group: str | None = None) -> int:
        """Submit every step the schedule admits right now; the
        priority board may hold one back (``held`` — its slot stays
        reserved in the schedule). Returns the counted-failure
        delta."""
        failed = 0
        for step in schedule.admissible(datetime.now(CHINA_TZ)):
            blocker = self._blocking_claimant(step.priority, step.src_host,
                                              tag, group)
            if blocker is not None:
                self._hold_step(tag, file, step.num,
                                f"priority board ({blocker})")
                held[step.num] = blocker
                continue
            if self._submit_step(tag, file, step, pending):
                # Unroutable / unreachable owner: no child to poll — the
                # submit already counted and recorded the failure.
                schedule.finish(step)
                failed += 1
            else:
                logger.info("orchestration %s: start %s[%s] %s", file,
                            step.num, step.src_host or "serial",
                            step.script)
        return failed

    def _resume_held(self, tag: str, file: str, schedule: StepSchedule,
                     pending: dict[str, tuple[OrchestrationStep, StepRoute]],
                     held: dict[str, str],
                     group: str | None = None) -> int:
        """Submit the held steps whose blocker has cleared. Returns the
        counted-failure delta."""
        failed = 0
        for num in list(held):
            step = schedule.active(num)
            blocker = self._blocking_claimant(step.priority, step.src_host,
                                              tag, group)
            if blocker is not None:
                continue
            del held[num]
            logger.info("orchestration %s step %s (%s): priority "
                        "board clear — resuming", file, num, step.script)
            if self._submit_step(tag, file, step, pending):
                schedule.finish(step)
                failed += 1
        return failed

    @staticmethod
    def _log_gates(file: str, schedule: StepSchedule,
                   logged: set[str]) -> None:
        """Log, once per step, that it is holding for its publish
        gate."""
        now = datetime.now(CHINA_TZ)
        for step in schedule.still_waiting():
            at = schedule.gate(step, now)
            if at is not None and step.num not in logged:
                logged.add(step.num)
                logger.info(
                    "orchestration %s step %s (%s): holding for "
                    "its publish gate %s (%.0fs)", file, step.num,
                    step.script, step.not_before,
                    (at - now).total_seconds())

    # ------------------------------------------------------------------
    # priority give-way (the runner is the priority board)
    # ------------------------------------------------------------------

    def register_claim(self, tag: str, priority: int,
                       src_host: str | None, label: str) -> None:
        """Put an EXTERNAL runner's in-flight child (the /non-daily
        drive's running re-run) on the give-way board under ``tag`` —
        from here on the board treats it like a running step of another
        run: its ``priority`` feeds the strictly-higher test, its
        ``src_host`` the same-src test. Re-registering a tag replaces
        its claim (the resume path re-registers the same tag)."""
        with self._lock:
            self._external_claims[tag] = {"priority": priority,
                                          "src_host": src_host,
                                          "label": label}

    def release_claim(self, tag: str) -> None:
        """Drop the external claim under ``tag`` — every drive exit
        path (exit, abandon, resume-submit failure) releases in a
        finally."""
        with self._lock:
            self._external_claims.pop(tag, None)

    def priority_claims(self, exclude_tag: str | None = None,
                        exclude_group: str | None = None
                        ) -> PriorityBoard:
        """The give-way board over the RUNNING steps of in-flight runs
        PLUS the registered external claims (the /non-daily drive's
        running re-runs via :meth:`register_claim`) — the board this
        runner's lower-ranked steps (and the drive itself) poll.
        ``exclude_tag`` drops the caller's own tag: same-run steps never
        block each other (a run's schedule already orders its own steps),
        and a drive excludes its own registered claim. ``exclude_group``
        drops the runs of the caller's own DRIVE GROUP from the
        strictly-higher test only (``OrchestrationRunRequest.group``):
        the task driver that started them has already ordered its tasks
        by dependency and priority — a build's downloads are settled
        before it starts — so an unrelated higher-rank task-run of the
        same pass must neither park nor stop it (a news crawl beside a
        data build). The same-src rule keeps applying across groups and
        within one: two children of one host group never overlap."""
        with self._lock:
            claims: dict[int, list[str]] = {}
            src_claims: dict[str, list[str]] = {}
            for run in self._runs.values():
                if run["state"] != "running" or run["tag"] == exclude_tag:
                    continue
                same_group = (exclude_group is not None
                              and run.get("group") == exclude_group)
                for record in run["steps"].values():
                    if record["state"] != "running":
                        continue
                    label = (f"{run['file']}#{record['num']} "
                             f"{record['script']}")
                    if not same_group:
                        claims.setdefault(record["priority"],
                                          []).append(label)
                    src_host = record.get("src_host")
                    if src_host:
                        src_claims.setdefault(src_host, []).append(label)
            for tag, claim in self._external_claims.items():
                if tag == exclude_tag:
                    continue
                claims.setdefault(claim["priority"], []).append(
                    claim["label"])
                if claim["src_host"]:
                    src_claims.setdefault(claim["src_host"], []).append(
                        claim["label"])
            return PriorityBoard(claims=claims, src_claims=src_claims)

    def _group_of(self, tag: str) -> str | None:
        """The drive group of the run under ``tag`` (None for an
        ordinary tier run or an unknown tag)."""
        with self._lock:
            run = self._runs.get(tag)
            return run.get("group") if run is not None else None

    def _blocking_claimant(self, priority: int, src_host: str | None,
                           exclude_tag: str,
                           group: str | None = None) -> str | None:
        """The blocker for a would-run step, if any (None = clear to
        run). A claim STRICTLY above ``priority`` blocks as before; a
        claim on the SAME ``src_host`` blocks too — same-src children
        never overlap regardless of rank (the equal-priority case the
        rank alone cannot order). Equal-priority, different-src claims
        never block — same-rank runs stay concurrent, as before. Runs of
        the caller's own drive ``group`` are left out of the
        strictly-higher test (:meth:`priority_claims`)."""
        board = self.priority_claims(exclude_tag, exclude_group=group)
        top = max((p for p in board.claims if p > priority), default=None)
        if top is not None:
            return f"{board.claims[top][0]} [P{top}]"
        if src_host:
            busy = board.src_claims.get(src_host)
            if busy:
                return f"src {src_host} busy: {busy[0]}"
        return None

    def _submit_step(self, tag: str, file: str, step: OrchestrationStep,
                     pending: dict[str, tuple[OrchestrationStep, StepRoute]],
                     ) -> int:
        """Submit one step to its OWNING area server (POST /jobs/run
        there — its registry spawns and parents the child; the dedupe
        still applies, two tiers racing one module converge on the same
        tag). Returns the counted-failure delta (1 on a submit failure,
        else 0). NO in-process fallback: an unroutable module fails the
        step, and an unreachable owning server is retried only through
        its bounded restart window
        (:meth:`_submit_with_restart_window`) before the step fails."""
        with self._lock:
            record = self._runs[tag]["steps"][step.num]
            record["state"] = "running"
            # A queued step re-entering its retry: no next try is pending.
            record["retry_at"] = None
        step_tag = f"{tag}:{step.num}:{step.script}"
        try:
            route = self._router.route(step.script)
        except UnroutedModuleError as exc:
            logger.error("orchestration %s step %s (%s): unrouted — %s",
                         file, step.num, step.script, exc)
            with self._lock:
                record.update(state="failed", exit_code=None,
                              tag=step_tag)
            record_service_error(
                f"orchestration {file} step {step.num} submit failed "
                f"({step.script}): {exc}",
                dedupe_key=f"submit:{step.script}",
                detail={"tier": file, "step": step.num,
                        "script": step.script, "args": step.args,
                        "error": str(exc), "tag": step_tag},
                service=step.script,
            )
            return 1
        try:
            entry_tag, already = self._submit_with_restart_window(
                route, step, step_tag)
        except Exception as exc:  # noqa: BLE001 — a submit failure is
            logger.exception(  # counted, never fatal
                "orchestration step submit failed (%s at %s)",
                step.script, route.base_url)
            with self._lock:
                record.update(state="failed", exit_code=None,
                              tag=step_tag)
            record_service_error(
                f"orchestration {file} step {step.num} submit failed "
                f"({step.script} at {route.area} {route.base_url}): {exc}",
                dedupe_key=f"submit:{step.script}",
                detail={"tier": file, "step": step.num,
                        "script": step.script, "args": step.args,
                        "area": route.area, "base_url": route.base_url,
                        "error": str(exc), "tag": step_tag},
                service=step.script,
            )
            return 1
        with self._lock:
            record["tag"] = entry_tag
        if already:
            # Same tag in flight — the owning registry deduped; poll the
            # SAME entry (two tiers racing one module converge).
            logger.info("orchestration %s step %s (%s) deduped to an "
                        "in-flight run", file, step.num, step.script)
        pending[entry_tag] = (step, route)
        return 0

    def _submit_with_restart_window(
            self, route: StepRoute, step: OrchestrationStep,
            step_tag: str) -> tuple[str, bool]:
        """Submit one step, riding out the owning area's RESTART WINDOW:
        a transport-level failure (status_code None — connection
        refused / timeout: the resident supervisor just SIGTERMed and
        respawned the server, a first-class event whenever sources
        change) is retried at the poll cadence for up to
        ``_AREA_UNREACHABLE_CAP_S`` before the step counts as a failed
        submit — the same bound the status-poll side already tolerates
        (2026-11-25: one analyzer restart mid-wave failed 14 instant
        submits and the whole tier). An HTTP-level failure (a live
        server's non-2xx answer) re-raises immediately — retrying a
        definite answer only delays the counted failure."""
        deadline = time.monotonic() + _AREA_UNREACHABLE_CAP_S
        warned = False
        while True:
            try:
                return self._steps.submit(
                    route, step.script, step.args, step_tag)
            except InternalRequestError as exc:
                if exc.status_code is not None:
                    raise
                if time.monotonic() >= deadline:
                    raise
                if not warned:
                    warned = True
                    logger.warning(
                        "orchestration step submit to %s at %s "
                        "unreachable (%s) — retrying for up to %.0fs "
                        "(resident restart window)",
                        step.script, route.base_url, exc,
                        _AREA_UNREACHABLE_CAP_S)
                time.sleep(_STEP_POLL_S)

    def _statuses_for(self, pending: dict[str, tuple[OrchestrationStep,
                                                    StepRoute]],
                      ) -> tuple[dict[str, dict], set[str], set[str]]:
        """One merged status fetch across the pending steps' owning
        servers (ONE GET /jobs/status per distinct base_url per poll
        tick). Returns (tag → status, unreachable base_urls, this-tick
        fetch-failed base_urls). An area whose fetch fails is tolerated
        for ``_AREA_UNREACHABLE_CAP_S`` — its steps just keep pending
        (the schedule loop holds them on the fetch-failed set; a
        transient blip never fails a healthy child — a resident
        staleness restart is exactly such a window); past the cap its
        base_url is also returned in the unreachable set and the
        schedule loop fails those
        steps like a lost run."""
        by_area: dict[str, tuple[StepRoute, list[str]]] = {}
        for entry_tag, (_step, route) in pending.items():
            group = by_area.setdefault(route.base_url, (route, []))
            group[1].append(entry_tag)
        merged: dict[str, dict] = {}
        unreachable: set[str] = set()
        blipped: set[str] = set()
        now = time.monotonic()
        for base_url, (route, tags) in by_area.items():
            try:
                merged.update(self._steps.status_many(route, tags))
            except Exception as exc:  # noqa: BLE001 — bounded below
                blipped.add(base_url)
                since = self._area_unreachable_since.setdefault(
                    base_url, now)
                logger.warning(
                    "orchestration: status poll of %s (%s) failed since "
                    "%.0fs: %s", route.area, base_url, now - since, exc)
                if now - since >= _AREA_UNREACHABLE_CAP_S:
                    unreachable.add(base_url)
                continue
            self._area_unreachable_since.pop(base_url, None)
        return merged, unreachable, blipped

    def _stop_at(self, route: StepRoute, entry_tag: str, file: str,
                 step: OrchestrationStep) -> None:
        """The give-way stop at the OWNING server (best effort — a
        failed stop only logs; the SIGTERM ladder is the child-facing
        backstop and _await_run_exit bounds the wait either way)."""
        try:
            self._steps.stop(route, entry_tag)
        except Exception as exc:  # noqa: BLE001 — never fatal to a run
            logger.warning("orchestration %s step %s (%s): give-way stop "
                           "at %s failed: %s", file, step.num, step.script,
                           route.base_url, exc)

    def _hold_step(self, tag: str, file: str, num: str,
                   reason: str) -> None:
        """Park one step in the ``waiting_priority`` state until the
        higher-priority run clears (the schedule loop resumes it)."""
        with self._lock:
            self._runs[tag]["steps"][num]["state"] = "waiting_priority"
        logger.info("orchestration %s step %s waiting_priority: %s",
                    file, num, reason)

    def _fail_step(self, tag: str, file: str, step: OrchestrationStep,
                   code: int | None, reason: str) -> int:
        """Mark one step failed with a detail line (the defensive
        give-way branch); returns the counted-failure delta."""
        with self._lock:
            self._runs[tag]["steps"][step.num].update(
                state="failed", exit_code=code)
        logger.error("orchestration %s step %s (%s): %s",
                     file, step.num, step.script, reason)
        record_service_error(
            f"orchestration {file} step {step.num} ({step.script}) "
            f"FAILED: {reason}",
            dedupe_key=f"exit:{step.script}",
            detail={"tier": file, "step": step.num,
                    "script": step.script, "exit_code": code,
                    "reason": reason},
            service=step.script,
        )
        return 1

    def _await_run_exit(self, entry_tag: str, route: StepRoute) -> bool:
        """Poll one tag AT ITS OWNING SERVER to its exit (a give-way-
        stopped child: SIGTERM grace then SIGKILL bounds the child; the
        cap only guards a stalled registry sweep or an unreachable
        area). False when still running at the cap."""
        deadline = time.monotonic() + _YIELD_EXIT_CAP_S
        while time.monotonic() < deadline:
            try:
                status = self._steps.status_many(
                    route, [entry_tag]).get(entry_tag)
            except Exception:  # noqa: BLE001 — unreachable: keep waiting
                status = {"running": True}
            if status is None or not status.get("running", True):
                return True
            time.sleep(_STEP_POLL_S)
        return False

    def status(self, tag: str) -> OrchestrationRunStatus:
        with self._lock:
            run = self._runs.get(tag)
            if run is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"no orchestration run under tag {tag!r}")
            steps = [OrchestrationStepStatus(**record)
                     for record in run["steps"].values()]
            return OrchestrationRunStatus(
                tag=run["tag"], file=run["file"], state=run["state"],
                steps=steps)

    def in_flight(self) -> OrchestrationInFlightResponse:
        """Every currently-running tier run — the maintainer's nightly
        chain adopts a same-file run instead of racing it (the old
        per-tier flock await). A task-level run reports scope
        ``tasks`` with the step scripts it still holds: it stands for
        ONE task, never for its tier."""
        with self._lock:
            return OrchestrationInFlightResponse(runs=[
                OrchestrationInFlightRun(
                    tag=r["tag"], file=r["file"],
                    scope=r.get("scope", "tier"),
                    services=(sorted({rec["script"]
                                      for rec in r["steps"].values()
                                      if rec["state"] not in _LEFT_RUN})
                              if r.get("scope") == "tasks" else []))
                for r in self._runs.values() if r["state"] == "running"])


router = APIRouter(tags=["orchestration"])


@router.get("/orchestration", response_model=list[str])
async def list_orchestration() -> list[str]:
    """The orchestration file names (bare, .json stripped)."""
    return sorted(p.stem for p in ORCHESTRATION_DIR.glob("*.json"))


# Declared before /orchestration/{file} — the path-param route would
# otherwise capture "in-flight" as a file name.
@router.get("/orchestration/in-flight",
            response_model=OrchestrationInFlightResponse)
async def orchestration_in_flight(
        request: Request) -> OrchestrationInFlightResponse:
    return request.app.state.orchestration.in_flight()


@router.get("/orchestration/{file}", response_model=OrchestrationPlan)
async def get_orchestration(file: str) -> OrchestrationPlan:
    return OrchestrationRunner.plan(file)


# Sync ``def`` on purpose — the arrange side runs the arranger's
# asyncio.run faces, which need the threadpool (an async def would call
# asyncio.run from the event loop's own thread and raise).
@router.post("/orchestration/run", response_model=OrchestrationRunAccepted)
def run_orchestration(request: Request, req: OrchestrationRunRequest
                      ) -> OrchestrationRunAccepted:
    """Start one tier run. ``arrange`` (the maintainer's nightly chain)
    first upserts the tier's arrangement verdicts
    (monitor.orchestration_task_state) and skips the not-due steps;
    ``force`` records the arrangement but runs every step anyway (the
    manual re-run escape hatch). ``only_services`` makes it a
    task-level run and ``group`` its drive group."""
    skip: set[str] = set()
    if req.arrange:
        arranged = request.app.state.arrangement.arrange([req.file])
        if not req.force:
            skip = set(arranged.not_due_services)
    return request.app.state.orchestration.start(
        req.file, skip_services=skip, only_services=req.only_services,
        group=req.group)


@router.get("/orchestration/run/{tag}",
            response_model=OrchestrationRunStatus)
async def orchestration_status(request: Request,
                               tag: str) -> OrchestrationRunStatus:
    return request.app.state.orchestration.status(tag)
