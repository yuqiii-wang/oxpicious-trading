"""server_cluster.maintainer.recycle — the high-workload RECYCLE face.

The action side of the continuous high-workload rule (2026-12-08,
user-directed): when the monitor's WorkloadWatch sees a process high on
CPU or GPU for ONE CONTINUOUS hour it POSTs ``/processes/{service}/
recycle`` HERE, and this server — the fleet's action executor (the
``/cache-drop`` precedent) — kills the process, waits TWO MINUTES
(``AreaConfig.recycle_wait_s``) and restarts it. The monitor is the
detector, never the killer: one process (it) computes, the other (this)
acts, and every recycle decision + outcome lands in the maintainer's
log and ``monitor.caution_log`` so the human sees the whole arc in the
Cautions tab.

Per target kind (``catalog.resolve_area`` — resident exact-match first,
then the longest module prefix):

* a RESIDENT of an area (a cluster server, an infra daemon, a stream
  poller, the stream watchdog) — the kill rides the OWNING scope
  server's ``POST /processes/{service}/stop``: desired state flips to
  ``stopped`` (persisted), the scope's supervisor terminates the child,
  and — the point of the detour — the supervisor does NOT race the
  two-minute wait by reviving its dead resident (a direct kill would be
  undone within one 5s poll). The delayed leg flips it back with
  ``POST /processes/{service}/start``. A scope server unreachable at
  request time cannot race anything (its supervisor is down): the kill
  falls back to a direct terminate here, and the delayed leg tries the
  scope start first, then an emergency local spawn the returning scope
  adopts (``find_running_module`` checked at fire time — never a
  duplicate).
* a JOB child (a pipeline run: ``downloads.*``, ``builds.*``, ...) —
  killed by direct terminate (planned-stop marked: no false abnormal-
  exit caution). The ORIGINAL invocation is read off the owning area's
  spawn ledger (``GET /jobs/spawn?pid=``) BEFORE the kill — the sweep
  that reaps the killed run drops that ledger entry ~5s after the death
  — and the delayed leg replays it (``POST /jobs/run``, same module +
  args + tag; the pipelines are incremental, so a re-run resumes what
  the kill interrupted). No recorded invocation → killed and NOT
  restarted (the caution says so).

Refusals (409): this server's own module path (a process cannot
reliably recycle itself), the monitor server (the stream watchdog owns
its life — the mutual pair must stand), and a nightly chain pass in
flight (the pass's step children are job runs; killing one mid-pass
fails the tier — the detector defers too, this is the second net).
One in-flight recycle per service (a second request while the two-
minute window runs answers ``ok=false, action=already_recycling``).

Crash safety: the pending plan (kill done, restart due) persists under
the gitignored ``server_cluster/_state/pending_recycles.json`` — a
maintainer restart between the legs re-schedules the overdue restart on
boot (``resume_pending``, after a settle) instead of leaving the
resident desired-stopped forever (a desired-stopped resident is
invisible to the fleet ensure-up, so nothing else would bring it back).

HTTP shape follows the maintainer's routes: a sync ``def`` (the kill
leg is blocking work — the jobs runner's rationale), pydantic bodies,
and cautions written best-effort from the delayed thread.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from .._common.catalog import RECYCLE_FORBIDDEN, resolve_area
from .._common.config import STATE_DIR, AreaConfig
from .._common.maintainer_client import pipeline_pass_in_flight
from .._common.process_manager import ProcessManager, find_running_module

logger = logging.getLogger(__name__)

# The service charset (the emergency face's rule — same routes family).
_SERVICE_CHARSET = set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.")

# The scope-server stop POST bounds: the scope's terminate grace (10s
# default) + its HTTP overhead, padded.
_STOP_TIMEOUT_S = 25.0
_SPAWN_READ_TIMEOUT_S = 5.0
_START_TIMEOUT_S = 15.0

# A plan resumed from the pending file fires at least this long after
# boot — the scope servers may still be coming up themselves, and the
# find_running_module checks at fire time keep a raced revival honest.
_RESUME_SETTLE_S = 90.0

_PLANS_PATH = STATE_DIR / "pending_recycles.json"


class RecycleRequest(BaseModel):
    """POST /processes/{service}/recycle — the detector's ask."""

    pid: int | None = Field(default=None,
                            description="The high-usage process's pid "
                            "(the audit row's; resolved from /proc when "
                            "omitted).")
    reason: str = Field(default="continuous high workload",
                        description="One-line cause for the trail.")
    source: str = Field(default="monitor.workload",
                        description="Who asked (the detector's face).")
    kind: str | None = Field(default=None,
                             description="Which signal stayed high: "
                             "cpu | gpu | cpu+gpu.")
    duration_s: float | None = Field(
        default=None, description="The continuous-high streak length "
        "at fire time.")
    evidence: dict[str, Any] | None = Field(
        default=None, description="Streak tail / thresholds for the "
        "caution trail.")


class RecycleResponse(BaseModel):
    """The recycle verdict: the kill leg ran IN the request, the restart
    leg is scheduled ``restart_due_s`` out (or already ran, on a resumed
    plan). ``ok`` False = refused or nothing to do; the ``detail`` says
    which."""

    service: str
    ok: bool
    action: str = Field(description="stopping | nothing_running | "
                        "already_recycling")
    killed_pid: int | None = None
    restart_due_s: float | None = None
    restart_at: str | None = None
    detail: str | None = None


class _Plan(BaseModel):
    """One kill-done-restart-pending record (the in-flight table AND the
    pending file's row shape)."""

    service: str
    area: str
    base_url: str
    is_resident: bool
    pid: int | None = None
    killed_by: str = "scope_stop"
    # The job child's ledgered invocation (None for residents and for
    # runs with no recorded spawn record — those are not restarted).
    entry: dict[str, Any] | None = None
    requested_at: float = Field(default_factory=time.time)
    due_at: float = 0.0
    reason: str = ""
    kind: str | None = None
    duration_s: float | None = None

    def due_iso(self) -> str:
        return datetime.fromtimestamp(
            self.due_at, tz=timezone.utc).isoformat(timespec="seconds")


class RecycleCoordinator:
    """The kill → wait → restart state machine (ONE per maintainer; the
    route and the boot-time resume share the instance)."""

    def __init__(self, config: AreaConfig, processes: ProcessManager) -> None:
        self._config = config
        self._processes = processes
        self._wait_s = float(config.recycle_wait_s)
        self._lock = threading.Lock()
        self._inflight: dict[str, _Plan] = {}
        self._load_plans()

    # ------------------------------------------------------------------
    # the request (kill leg runs here; restart leg scheduled)
    # ------------------------------------------------------------------

    def request(self, service: str, req: RecycleRequest) -> RecycleResponse:
        """Validate + run the kill leg + schedule the restart. The route
        has already refused self/monitor/unknown; the chain-pass gate and
        the in-flight dedupe live here."""
        if pipeline_pass_in_flight():
            return RecycleResponse(
                service=service, ok=False, action="refused",
                detail="a nightly chain pass is in flight — recycle "
                       "refused to protect the pass")
        found = resolve_area(service)
        if found is None:
            return RecycleResponse(service=service, ok=False,
                                   action="refused",
                                   detail="no area owns this service")
        area, base_url, is_resident = found
        with self._lock:
            if service in self._inflight:
                plan = self._inflight[service]
                return RecycleResponse(
                    service=service, ok=False, action="already_recycling",
                    restart_due_s=max(0.0, plan.due_at - time.time()),
                    detail=f"kill already done, restart due {plan.due_iso()}")
            plan = self._kill(service, req, area, base_url, is_resident)
            if plan is None:
                return RecycleResponse(
                    service=service, ok=True, action="nothing_running",
                    detail="no running instance found — nothing killed, "
                           "nothing to restart")
            plan.due_at = time.time() + self._wait_s
            self._inflight[service] = plan
            self._save_plans()
        self._schedule(plan)
        logger.info(
            "[RECYCLE] %s (pid %s): killed (%s), %s restart scheduled "
            "for %s — reason: %s; kind=%s streak=%.0fs",
            service, plan.pid, plan.killed_by,
            "resident" if is_resident else "job", plan.due_iso(),
            req.reason, req.kind, req.duration_s or 0.0)
        return RecycleResponse(
            service=service, ok=True, action="stopping",
            killed_pid=plan.pid,
            restart_due_s=self._wait_s, restart_at=plan.due_iso(),
            detail=f"kill done via {plan.killed_by}; restart leg "
                   f"scheduled ({'scope start' if is_resident else 'job re-run'})")

    # -- the kill leg ------------------------------------------------------

    def _kill(self, service: str, req: RecycleRequest, area: str,
              base_url: str, is_resident: bool) -> _Plan | None:
        """Kill the running instance NOW; return the pending plan (None =
        nothing was running). Residents: the scope server's stop route
        (desired-state safe — no supervisor race); its being unreachable
        means its supervisor cannot race either, so a direct terminate is
        the fallback. Job children: read the spawn ledger FIRST (the
        reaping sweep drops the entry minutes before the restart leg
        fires), then terminate directly."""
        from _common.internal_request import InternalRequestError, request_json

        entry: dict[str, Any] | None = None
        pid: int | None = req.pid
        killed_by = "scope_stop"
        if is_resident:
            try:
                request_json("POST",
                             f"{base_url}/processes/{service}/stop",
                             timeout_s=_STOP_TIMEOUT_S)
                pid = None  # the scope did the terminating
            except InternalRequestError as exc:
                # Scope down (or older than the config): kill here — no
                # live supervisor to race the restart window.
                killed_by = "direct"
                logger.warning(
                    "[RECYCLE] %s: scope stop failed (%s) — direct "
                    "terminate fallback", service, exc)
                pid = find_running_module(service)
                if pid is not None:
                    self._processes.terminate(pid, service)
        else:
            pid = pid or find_running_module(service)
            if pid is None:
                return None
            try:
                found = request_json(
                    "GET", f"{base_url}/jobs/spawn?pid={pid}",
                    timeout_s=_SPAWN_READ_TIMEOUT_S)
                entry = found if isinstance(found, dict) else None
            except InternalRequestError as exc:
                logger.warning(
                    "[RECYCLE] %s: no spawn record for pid %s (%s) — "
                    "it will NOT be restarted", service, pid, exc)
            killed_by = "direct"
            self._processes.terminate(pid, service)
        return _Plan(service=service, area=area, base_url=base_url,
                     is_resident=is_resident, pid=pid, killed_by=killed_by,
                     entry=entry, reason=req.reason, kind=req.kind,
                     duration_s=req.duration_s)

    # ------------------------------------------------------------------
    # the restart leg (timer thread / boot resume)
    # ------------------------------------------------------------------

    def _schedule(self, plan: _Plan, delay_s: float | None = None) -> None:
        timer = threading.Timer(
            self._wait_s if delay_s is None else delay_s,
            self._restart_leg, args=(plan.service,))
        timer.daemon = True
        timer.name = f"recycle-restart-{plan.service}"
        timer.start()

    def _restart_leg(self, service: str) -> None:
        """The delayed half: bring the service back (never raises — the
        timer thread must not die loudly). The plan is dropped from the
        in-flight table FIRST so a new recycle can follow this one."""
        with self._lock:
            plan = self._inflight.pop(service, None)
            if plan is None:
                return
            self._save_plans()
        try:
            outcome = self._bring_back(plan)
        except Exception:  # noqa: BLE001 — a failed leg must not die loud
            logger.exception("[RECYCLE] %s: restart leg failed", service)
            outcome = {"restarted": False, "detail": "restart leg errored "
                       "(see the maintainer log)"}
        self._caution(plan, outcome)

    def _bring_back(self, plan: _Plan) -> dict[str, Any]:
        """One service's revival. Anything already running (a returned
        scope server revived it, an operator got there first) is left
        alone — the leg is idempotent by the /proc scan."""
        from _common.internal_request import InternalRequestError, request_json

        service = plan.service
        live = find_running_module(service)
        if live is not None:
            logger.info("[RECYCLE] %s: already running as pid %d — "
                        "nothing spawned", service, live)
            return {"restarted": True, "pid": live,
                    "detail": "already running (revived elsewhere)"}
        if plan.is_resident:
            try:
                request_json("POST",
                             f"{plan.base_url}/processes/{service}/start",
                             timeout_s=_START_TIMEOUT_S)
                logger.info("[RECYCLE] %s: restarted via its scope "
                            "server (%s)", service, plan.area)
                return {"restarted": True, "pid": None,
                        "detail": f"scope start via {plan.area}"}
            except InternalRequestError as exc:
                # Scope still down: emergency local revival — the
                # returning scope's supervisor adopts the instance.
                logger.warning(
                    "[RECYCLE] %s: scope start failed (%s) — emergency "
                    "local spawn", service, exc)
                new_pid, _log = self._processes.spawn(service, [])
                return {"restarted": True, "pid": new_pid,
                        "detail": "emergency local spawn (scope down)"}
        entry = plan.entry
        if not entry:
            logger.warning(
                "[RECYCLE] %s: killed but NOT restarted — no recorded "
                "invocation (adopted run or swept ledger entry)",
                service)
            return {"restarted": False,
                    "detail": "no recorded invocation to replay"}
        body = {"module": entry.get("module", service),
                "args": list(entry.get("args") or []),
                "tag": entry.get("tag")}
        try:
            accepted = request_json(
                "POST", f"{plan.base_url}/jobs/run", json_body=body,
                timeout_s=_START_TIMEOUT_S)
            new_pid = accepted.get("pid") if isinstance(accepted, dict) \
                else None
            logger.info("[RECYCLE] %s: job re-run accepted (%s) — pid %s",
                        service, body["tag"], new_pid)
            return {"restarted": True, "pid": new_pid,
                    "detail": f"job re-run via {plan.area} "
                              f"(tag {body['tag']})"}
        except InternalRequestError as exc:
            # Scope down: replay locally with the recorded args (the
            # area's adoption sweep re-attaches the orphan on return).
            logger.warning(
                "[RECYCLE] %s: scope job re-run failed (%s) — local "
                "replay of the recorded invocation", service, exc)
            new_pid, _log = self._processes.spawn(
                body["module"], body["args"], exit_marker=True)
            return {"restarted": True, "pid": new_pid,
                    "detail": "local replay of the recorded invocation "
                              "(scope down)"}

    def _caution(self, plan: _Plan, outcome: dict[str, Any]) -> None:
        """One trail row per completed recycle (the Cautions tab's arc:
        the detector's warning alert → this completion note)."""
        from _common.caution_log import record as record_caution

        restarted = bool(outcome.get("restarted"))
        pid = outcome.get("pid")
        detail = outcome.get("detail", "")
        severity = "info" if restarted else "warning"
        title = (f"high-workload recycle of {plan.service} completed: "
                 f"killed pid {plan.pid}, restarted"
                 + (f" as pid {pid}" if pid else "")
                 if restarted else
                 f"high-workload recycle of {plan.service}: killed pid "
                 f"{plan.pid}, NOT restarted ({detail})")
        try:
            record_caution(
                source="service", severity=severity, title=title,
                dedupe_key=f"high-workload-recycle:{plan.service}",
                service=plan.service,
                detail={"kind": plan.kind, "duration_s": plan.duration_s,
                        "reason": plan.reason, "killed_pid": plan.pid,
                        "killed_by": plan.killed_by,
                        "restarted": restarted, "new_pid": pid,
                        "how": detail, "area": plan.area},
            )
        except Exception:  # noqa: BLE001 — cautioning never fails a leg
            logger.warning("recycle caution record failed", exc_info=True)

    # ------------------------------------------------------------------
    # the pending plan file (crash safety)
    # ------------------------------------------------------------------

    def _load_plans(self) -> None:
        """Seed the in-flight table from the pending file (no scheduling
        here — ``resume_pending`` at startup decides what fires)."""
        try:
            doc = json.loads(_PLANS_PATH.read_text(encoding="utf-8"))
            self._inflight = {
                service: _Plan.model_validate(raw)
                for service, raw in doc.items()
            }
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            logger.warning("pending recycle plans unreadable (%r) — "
                           "starting empty", exc)
            self._inflight = {}

    def _save_plans(self) -> None:
        """Rewrite the pending file from the in-flight table (called
        under the lock; atomic replace — the residents-state precedent)."""
        try:
            _PLANS_PATH.parent.mkdir(parents=True, exist_ok=True)
            tmp = _PLANS_PATH.with_suffix(".tmp")
            tmp.write_text(json.dumps(
                {service: plan.model_dump()
                 for service, plan in self._inflight.items()},
                indent=2), encoding="utf-8")
            os.replace(tmp, _PLANS_PATH)
        except OSError as exc:
            logger.warning("pending recycle plans write failed (%r)", exc)

    def resume_pending(self) -> int:
        """Boot-time half-legs: every pending plan gets its restart leg —
        overdue ones after the settle guard, future ones at (due + settle
        when already past — never before now). Returns how many legs were
        scheduled."""
        scheduled = 0
        now = time.time()
        with self._lock:
            plans = list(self._inflight.values())
        for plan in plans:
            delay = max(_RESUME_SETTLE_S, plan.due_at - now
                        + _RESUME_SETTLE_S)
            logger.warning(
                "[RECYCLE] %s: resuming the interrupted restart leg "
                "(kill happened %.0fs ago) — firing in %.0fs",
                plan.service, now - plan.requested_at, delay)
            self._schedule(plan, delay_s=delay)
            scheduled += 1
        return scheduled


# ---------------------------------------------------------------------------
# router
# ---------------------------------------------------------------------------

class _RecycleGate:
    """The route's static refusals (the emergency face's shape: charset,
    self, the detector's host) — separate from the coordinator so the
    TestClient-level contract stays readable."""

    @staticmethod
    def validate(service: str) -> None:
        if not service or any(c not in _SERVICE_CHARSET for c in service) \
                or ".." in service:
            raise HTTPException(
                status_code=403,
                detail=f"{service!r} is not a recyclable service name")
        if service in RECYCLE_FORBIDDEN:
            raise HTTPException(
                status_code=409,
                detail=f"{service!r} is not recyclable through this face "
                "(a server cannot recycle itself, and the mutual "
                "monitor/watchdog pair stands)")


def build_recycle_router(coordinator: RecycleCoordinator) -> APIRouter:
    """``POST /processes/{service}/recycle`` over ONE coordinator."""
    router = APIRouter(tags=["recycle"])

    @router.post("/processes/{service}/recycle",
                 response_model=RecycleResponse)
    def recycle_process(service: str,
                        req: RecycleRequest) -> RecycleResponse:
        """Kill the high-usage process, wait ``recycle_wait_s`` (two
        minutes by default), bring it back. Sync def on purpose (the
        kill leg is blocking work — the jobs runner's rationale)."""
        _RecycleGate.validate(service)
        return coordinator.request(service, req)

    return router
