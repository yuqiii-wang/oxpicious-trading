"""server_cluster.maintainer.halt — the HALT face (2026-12-15).

User-directed ("in maintainer add a request api, halt, by which
maintainer can pause currently running services and put them in queue,
it can takes scope what kinds of services to pause, such as only move
non downloads services to queue"): ``POST /halt`` stops the RUNNING
orchestrated tasks of a SCOPE and hands them back to the to-run queue
— the maintenance engine's own pickup (the 10-minute proactive queue
driver, the nightly chain, the 07:15 backfill) brings them back when
the halt lifts. Built for the developer's "the machine is mine for an
hour" ask: the computation-intensive non-download stages (builds /
analysis / strategy — the GPU / RAM / DB-write work) pause, the
downloads keep flowing.

THE SCOPE — what kinds of services to pause:

========================  ==========================================
scope                     every orchestrated task whose service name
========================  ==========================================
``all``                   any (residents excluded — they are never
                          queue work)
``downloads``             ``downloads.*`` (the name-prefix rule the
                          pools and bands use)
``non_downloads``         everything else — builds / analysis /
                          strategy / news / monitoring (THE default:
                          the computation-intensive stages)
``builds.text`` …         a rooted dotted prefix — that service alone
                          if it is one, else everything under it (the
                          ``dependent_prev_task`` entry vocabulary)
========================  ==========================================

A bare tier name is refused (422) — name kinds, not files; ``downloads``
covers the download tier.

WHAT THE HALT DOES, in order:

1. REGISTERS the hold FIRST (:class:`HaltRegistry` — process-global in
   the maintainer): from this instant the task engine's drivers (the
   nightly drain, the 10-minute proactive queue driver, GET /task-plan)
   read every scope-matching task ``held`` — never started, never
   repair-re-started, its dependents ``waiting`` on it. While a halt is
   live the scope's freed capacity goes to whatever the queue still
   holds OUTSIDE the scope (a ``non_downloads`` halt leaves the
   downloads the whole machine).
2. STOPS the live children (:class:`HaltExecutor`): every in-flight
   run on the monitor's runner (task-level and whole-tier alike) has
   its RUNNING steps of matching services stopped at their OWNING
   area servers (``POST /jobs/{tag}/stop`` — the runner's own give-way
   stop face; SIGTERM → grace → SIGKILL). The pipelines are
   incremental: a re-run resumes what the stop interrupted. Residents
   are skipped (a stream poller's life is a RECYCLE, never a halt),
   and an ad-hoc run outside the runner (a singleton run, an
   ``analysis-run`` child) is not a halt target — stop those from
   their own pages.
3. THE QUEUE PICKS THEM BACK UP: a stopped child closes its audit row
   NON-normally, so its arrangement row keeps reading due with no
   success since — the task sits in the Monitor UI's to-run queue.
   The held exit is a non-normal one, so the queue's own 1h FAILURE
   BACKOFF (:data:`_common.service_heartbeat.DAILY_RERUN_WINDOW`)
   stands in front of the re-run — which the default
   ``resume_after_min = 60`` dovetails exactly: when the halt lifts by
   itself, the next queue tick re-runs the tasks unheld. Lifting
   EARLIER (``POST /halt/resume``) re-opens the tasks to the drivers
   at once — the chain passes (the nightly chain, the 07:15 backfill)
   retry a due row immediately, the queue driver at the backoff's
   boundary. ``resume_after_min: null`` holds until an explicit lift.
   The registry is IN-MEMORY like the runner's own run table: a
   maintainer restart lifts every halt (the backoff and the idle gates
   still guard the machine), and the action lands an info row in the
   Cautions tab.

A halt is ALLOWED mid-chain-pass — pausing the nightly chain's
computation-heavy stages while it runs is the face's primary use
(the drivers hold the scope's tasks and report them ``halted`` in the
pass record, the pass continues with what is outside the scope, and
``GET /pipeline/last-pass`` shows the halted tiers truthfully).
"""
from __future__ import annotations

import logging
import threading
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Callable

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from _common.caution_log import record as record_caution
from _common.internal_request import InternalRequestError, request_json
from _common.service_heartbeat import is_resident_for
from server_cluster._common.catalog import resolve_area
from server_cluster.maintainer.pipeline import (
    DAILY_CHAIN, MonitorOrchestrationClient, MonitorOrchestrationError,
    NIGHTLY_CHAIN)
from server_cluster.maintainer.task_graph import TaskGraph

logger = logging.getLogger(__name__)

_CAUTION_SERVICE = "server_cluster.maintainer"

SCOPE_ALL = "all"
SCOPE_DOWNLOADS = "downloads"
SCOPE_NON_DOWNLOADS = "non_downloads"

_DOWNLOADS_PREFIX = "downloads."

# The stop POST at an owning area server — the OwningStepsClient stop
# bound (10s: SIGTERM grace + HTTP overhead, padded).
_STOP_TIMEOUT_S = 10.0

# The default hold — the queue's failure-backoff window: a stopped run
# is a non-normal exit, so the queue would hold the re-run 1h anyway;
# the halt lifting at exactly that boundary hands the tasks back to a
# queue that is ready to run them.
_DEFAULT_RESUME_AFTER_MIN = 60

_SCOPE_CHARSET = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.")


def validate_scope(scope: str) -> str:
    """The scope's static shape — 422 with the vocabulary when it does
    not fit: a reserved word, or a rooted dotted name (a service or a
    service prefix; a bare tier file name is refused — name kinds)."""
    if scope in (SCOPE_ALL, SCOPE_DOWNLOADS, SCOPE_NON_DOWNLOADS):
        return scope
    if not scope or "." not in scope \
            or any(c not in _SCOPE_CHARSET for c in scope) \
            or scope.startswith(".") or scope.endswith(".") \
            or ".." in scope:
        raise HTTPException(
            status_code=422,
            detail=f"scope {scope!r} is not a halt scope — "
                   f"{SCOPE_ALL} | {SCOPE_DOWNLOADS} | "
                   f"{SCOPE_NON_DOWNLOADS} | a dotted service prefix "
                   "(e.g. builds.text)")
    return scope


def scope_matches(scope: str, service: str) -> bool:
    """Whether ``service`` is inside ``scope`` — the registry's
    graph-free test (the drivers call it per task per tick): the
    reserved words by the name-prefix rules, a dotted scope by exact
    service or descendant (the ``dependent_prev_task`` entry
    vocabulary — ``builds.text`` is the loader service ALONE when it
    is a service, ``builds.stock`` everything under it)."""
    if scope == SCOPE_ALL:
        return True
    if scope == SCOPE_DOWNLOADS:
        return service.startswith(_DOWNLOADS_PREFIX)
    if scope == SCOPE_NON_DOWNLOADS:
        return not service.startswith(_DOWNLOADS_PREFIX)
    return service == scope or service.startswith(scope + ".")


class HaltStop(BaseModel):
    """One running step child the halt addressed."""

    service: str
    tag: str = Field(description="The owning server's entry tag.")
    area: str
    stopped: bool = Field(description="True when the owning server "
                          "addressed a run (a stop asked of a child "
                          "that just exited answers False — the run "
                          "was ending anyway).")


class HaltEntry(BaseModel):
    """One live halt — the registry's record and the GET /halt face."""

    scope: str
    halted_at: datetime
    resume_at: datetime | None = Field(
        default=None, description="When the hold lifts by itself "
        "(None = until an explicit POST /halt/resume).")
    source: str = Field(default="operator",
                        description="Who asked (the request's source "
                        "field — the trail's face).")
    stopped: list[HaltStop] = Field(
        default_factory=list, description="The running children the "
        "halt's stop leg addressed (its own pass; runs that started "
        "after the halt are held before their first start and never "
        "appear here).")


class HaltRequest(BaseModel):
    """POST /halt — pause a scope's orchestrated tasks into the
    to-run queue."""

    scope: str = Field(default=SCOPE_NON_DOWNLOADS,
                       description="What kinds of services to pause: "
                       "all | downloads | non_downloads | a dotted "
                       "service prefix.")
    resume_after_min: int | None = Field(
        default=_DEFAULT_RESUME_AFTER_MIN,
        description="Minutes until the hold lifts by itself (the "
        "default 60 dovetails the queue's 1h failure backoff after "
        "the stopped exits; null = until POST /halt/resume).")
    source: str = Field(default="operator",
                        description="Who asked — the caution trail's "
                        "face.")


class HaltResponse(BaseModel):
    """POST /halt — what the halt did."""

    entry: HaltEntry
    stopped: list[HaltStop] = Field(
        default_factory=list, description="The running children this "
        "halt's stop leg addressed.")
    held: list[str] = Field(
        default_factory=list, description="Every task of the daily "
        "chain's universe the halt now holds back (state ``held`` on "
        "GET /task-plan) — the running ones just stopped, the due ones "
        "queued behind the hold.")
    active: list[HaltEntry] = Field(
        default_factory=list, description="Every live halt after this "
        "one registered.")


class HaltLiftRequest(BaseModel):
    """POST /halt/resume — lift one halt (or all)."""

    scope: str | None = Field(
        default=None, description="The halt to lift (None = every "
        "live halt).")


class HaltLiftResponse(BaseModel):
    """POST /halt/resume — what lifted, what stays."""

    lifted: list[str] = Field(default_factory=list)
    active: list[HaltEntry] = Field(default_factory=list)


class HaltStatusResponse(BaseModel):
    """GET /halt — the live halts (in-memory: a maintainer restart
    lifts them all)."""

    active: list[HaltEntry] = Field(default_factory=list)


class HaltRegistry:
    """The live halts of ONE maintainer process (the task engine's
    drivers read it on every tick). Keyed by scope — a second halt of
    the same scope replaces the first (its resume window restarts).
    In-memory by design, like the runner's own run table: the backoff
    and the idle gates still guard the machine after a restart."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: dict[str, HaltEntry] = {}

    def halt(self, scope: str, resume_after_min: int | None,
             source: str) -> HaltEntry:
        now = datetime.now(timezone.utc)
        resume_at = (None if resume_after_min is None
                     else now + timedelta(minutes=resume_after_min))
        with self._lock:
            entry = HaltEntry(scope=scope, halted_at=now,
                              resume_at=resume_at, source=source)
            self._entries[scope] = entry
            return entry.model_copy()

    def note_stops(self, scope: str, halted_at: datetime,
                   stopped: list[HaltStop]) -> None:
        """Record the stop leg's outcome on the stored entry — only
        while it is still THIS halt (a raced same-scope halt replaced
        it; its own stops are noted by its own call)."""
        with self._lock:
            entry = self._entries.get(scope)
            if entry is not None and entry.halted_at == halted_at:
                entry.stopped = list(stopped)

    def lift(self, scope: str | None) -> list[str]:
        """Drop one halt (or every halt) — returns the lifted scopes."""
        with self._lock:
            if scope is None:
                lifted = list(self._entries)
                self._entries.clear()
                return lifted
            if self._entries.pop(scope, None) is not None:
                return [scope]
            return []

    def active(self, now: datetime | None = None) -> list[HaltEntry]:
        """The live halts — entries past ``resume_at`` are dropped
        first (lazy expiry; the drivers never consult a stale hold)."""
        now = now or datetime.now(timezone.utc)
        with self._lock:
            expired = [scope for scope, entry in self._entries.items()
                       if entry.resume_at is not None
                       and entry.resume_at <= now]
            for scope in expired:
                del self._entries[scope]
            return [entry.model_copy()
                    for entry in self._entries.values()]

    def holds(self, service: str, now: datetime | None = None
              ) -> HaltEntry | None:
        """The halt holding ``service`` back, if any (residents are
        never held — they are not queue work)."""
        if is_resident_for(service):
            return None
        for entry in self.active(now):
            if scope_matches(entry.scope, service):
                return entry
        return None


HALTS = HaltRegistry()
"""The maintainer process's ONE halt registry — the task engine's
drivers (:mod:`server_cluster.maintainer.task_driver`) and the halt
router share it."""


class HaltExecutor:
    """The stop leg: every in-flight run on the monitor's runner has
    its RUNNING steps of the scope stopped at their OWNING area
    servers. The runner's per-step record carries the owning server's
    entry tag (:meth:`MonitorOrchestrationClient.status`), so no tag
    arithmetic here — the runner owns the children, the halt only
    addresses them (the same face the runner's give-way stop uses)."""

    def __init__(self, client: MonitorOrchestrationClient) -> None:
        self._client = client

    def stop_matching(self, holds: Callable[[str], bool]) -> list[HaltStop]:
        """Stop every running step child whose service ``holds`` true.
        Best effort per step (a failed stop logs and continues — the
        give-way stop's own contract): the run records whatever exits
        it records, the board reads the truth."""
        stopped: list[HaltStop] = []
        try:
            runs = self._client.in_flight()
        except MonitorOrchestrationError as exc:
            logger.warning("halt: the in-flight read failed (%s) — the "
                           "hold is registered, nothing stopped this "
                           "pass", exc)
            return stopped
        for run in runs:
            try:
                status = self._client.status(run.tag)
            except MonitorOrchestrationError as exc:
                logger.warning("halt: run %s status read failed (%s) — "
                               "its running steps are not stopped by "
                               "this pass", run.tag, exc)
                continue
            for step in status.steps:
                if step.state != "running" or not step.tag:
                    continue   # parked / pending steps hold no child
                if is_resident_for(step.script) or not holds(step.script):
                    continue
                stopped.append(self._stop_one(step.script, step.tag))
        return stopped

    @staticmethod
    def _stop_one(service: str, tag: str) -> HaltStop:
        """One stop at the owning server (``POST /jobs/{tag}/stop`` —
        SIGTERM → grace → SIGKILL there; ``stopped_by_api`` is marked
        and the registry books the exit)."""
        found = resolve_area(service)
        if found is None:
            logger.warning("halt: %s resolves to no area — its run %s "
                           "is not stopped", service, tag)
            return HaltStop(service=service, tag=tag, area="?",
                            stopped=False)
        area, base_url, _resident = found
        url = (f"{base_url}/jobs/"
               f"{urllib.parse.quote(tag, safe='')}/stop")
        try:
            doc = request_json("POST", url, timeout_s=_STOP_TIMEOUT_S)
            stopped = bool(isinstance(doc, dict) and doc.get("stopped"))
        except InternalRequestError as exc:
            logger.warning("halt: stop of %s (%s) at %s failed: %s",
                           service, tag, base_url, exc)
            stopped = False
        else:
            logger.info("halt: %s (%s) stopped at %s — stopped=%s",
                        service, tag, area, stopped)
        return HaltStop(service=service, tag=tag, area=area,
                        stopped=stopped)


def _held_universe(scope: str) -> list[str]:
    """Every daily-chain task the scope now holds back — the POST
    response's ``held`` face (the same universe GET /task-plan
    evaluates; a resident is never held)."""
    graph = TaskGraph.load(DAILY_CHAIN, NIGHTLY_CHAIN)
    return sorted(service for service in graph.tasks
                  if not is_resident_for(service)
                  and scope_matches(scope, service))


def build_halt_router(pipeline) -> APIRouter:
    """The three routes over ONE registry + executor (``pipeline`` is
    the maintainer's :class:`~server_cluster.maintainer.pipeline.
    NightlyPipelineJob` — the halt rides its orchestration client,
    exactly like the drivers). Sync ``def`` on purpose: the stop leg
    is blocking control work (the jobs runner's rationale)."""
    executor = HaltExecutor(pipeline.orchestration_client())
    router = APIRouter(tags=["halt"])

    @router.post("/halt", response_model=HaltResponse)
    def halt_now(req: HaltRequest) -> HaltResponse:
        """Pause a scope's orchestrated tasks into the to-run queue:
        the hold registers first (the drivers stop starting the scope's
        tasks at once), then the running children stop at their owning
        servers. The tasks sit in the Monitor UI's to-run queue —
        arranged due, no normal exit — and the engine's pickup brings
        them back when the halt lifts (the default 60 min meets the
        queue's 1h failure backoff after the stopped exits)."""
        scope = validate_scope(req.scope)
        held = _held_universe(scope)
        if scope not in (SCOPE_ALL, SCOPE_DOWNLOADS, SCOPE_NON_DOWNLOADS) \
                and not held:
            raise HTTPException(
                status_code=422,
                detail=f"scope {scope!r} matches no orchestrated task "
                       "of the daily chain — nothing to halt")
        # The HOLD registers before the stops: a driver tick racing the
        # stop leg sees the hold and never starts over the dying child.
        entry = HALTS.halt(scope, req.resume_after_min, req.source)
        stopped = executor.stop_matching(
            lambda service: scope_matches(scope, service))
        HALTS.note_stops(scope, entry.halted_at, stopped)
        entry.stopped = stopped
        active = HALTS.active()
        record_caution(
            source="manual", severity="info",
            title=f"halt {scope}: {len(stopped)} running task(s) "
                  f"stopped, {len(held)} task(s) held back — the queue "
                  f"resumes them after the halt lifts",
            dedupe_key=f"halt:{scope}",
            detail={"scope": scope, "source": req.source,
                    "resume_after_min": req.resume_after_min,
                    "stopped": [s.model_dump() for s in stopped],
                    "held": held},
            service=_CAUTION_SERVICE)
        logger.info("halt %s (source %s, resume %s): stopped %s; held "
                    "back %s", scope, req.source,
                    entry.resume_at.isoformat() if entry.resume_at
                    else "until lifted",
                    [s.tag for s in stopped] or "nothing running", held)
        return HaltResponse(entry=entry, stopped=stopped, held=held,
                            active=active)

    @router.post("/halt/resume", response_model=HaltLiftResponse)
    def halt_resume(req: HaltLiftRequest) -> HaltLiftResponse:
        """Lift one halt (or every halt): the scope's tasks re-open to
        the drivers at once — a due row starts with the next drive
        (the chain passes retry at once; the queue driver's 1h failure
        backoff after the stopped exits still stands in front of the
        re-run, which the default resume window already outlived)."""
        if req.scope is not None:
            validate_scope(req.scope)
        lifted = HALTS.lift(req.scope)
        logger.info("halt resume: lifted %s — %d halt(s) stay live",
                    lifted or "nothing", len(HALTS.active()))
        return HaltLiftResponse(lifted=lifted, active=HALTS.active())

    @router.get("/halt", response_model=HaltStatusResponse)
    def halt_status() -> HaltStatusResponse:
        """The live halts (in-memory — a maintainer restart lifts them
        all; the per-task face of the hold is GET /task-plan's
        ``held`` state)."""
        return HaltStatusResponse(active=HALTS.active())

    return router
