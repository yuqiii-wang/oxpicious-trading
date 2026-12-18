"""server_cluster.maintainer.archive_repair — the archive-mode repair
pass.

The ``--archive`` run mode (user-directed 2026-12-16,
``_common.archive_compare``) is the full-history source-vs-DB repair of
every builds.* / analysis.* task: compare the source-of-record (the
staged csv/md files under ``temps/`` for builds that read them, the
upstream DB table for the DB→DB analysis tasks) against the target
tables over the FULL history — every missing record anywhere (an older
gap, the depth of the staged archive, e.g. the 2018+ archives), every
divergent value — then compute and load exactly those rows. It is a run
MODE of the existing missing-date build (never an archive task, no tier
registration — the 2026-12-04 rule stands), so NOTHING in the nightly
chain or the non-daily tiers ever runs it: the tiers' steps are plain
incremental. This job is the driver the user asked for (2026-12-17
"by maintainer to send request with arg of archive option to trigger
archive build and analysis calculation"): ONE on-demand pass that walks
the tiers' builds./analysis. steps in chain order and — per step — POSTs
the owning area server's ``POST /jobs/run`` with the step's own tier
args plus ``--archive``, then polls that run to its exit. The pass is
scheduled=False: it never fires, it runs when POSTed (the Monitor UI's
Orchestration page's maintenance panel carries the run button, the same
Express route every other maintenance job rides).

THE PLAN is read off the orchestration tier files at run time — the
step ``script`` and its ``args`` verbatim (the blessed argv the chain
would run: the ``--codes important`` scopes, the ``--families`` lists,
the ``--max-asks`` caps), never a second copy of the args here. A step
is included when its script starts with ``builds.`` or ``analysis.``
(the archive mode's surfaces; ``text.*`` steps declare no ``--archive``,
``downloads.*`` are the SOURCE side of every comparison — their archives
are already the staged files). ``--archive`` is appended to the args and
the run-mode conflicts are filtered: a step carrying ``--force`` or
``--date`` is skipped (``validate_archive_mode`` exits 2 on those — the
tier files carry none today, the filter is the guard). Tiers, in chain
order: builds_daily, news_daily (its builds.text steps), analysis_daily
— the daily band — then builds_semiannually, builds_once, builds_monthly,
analysis_weekly, analysis_monthly — the non-daily band, the
:data:`~server_cluster.maintainer.pipeline.NIGHTLY_CHAIN` relative order
restricted to the included tiers. Builds run before analysis (the
analysis tasks' upstream DB sources are the builds' outputs).

EXECUTION is SERIAL — one child at a time. Every step is a GPU build
(the archive plans span the full history), and two concurrent children
contend VRAM exactly as two chain tiers would; the chain runs its steps
serially for the same reason. Between steps the pass YIELDS to the
nightly chain: while a chain pass is running / live-resuming
(:meth:`~server_cluster.maintainer.pipeline.NightlyPipelineJob.last_pass`
— the same hold :class:`~server_cluster.maintainer.backfill_latest.
LatestSessionBackfillJob` takes) or inside the 90 minutes before the
chain's fire time on a trading day, no next child is spawned — the
on-demand repair must never take the nightly GPU window from the chain.
A child ALREADY running when the window opens runs to its exit; the
yield gates spawns, not polls.

Per step the run rides the area registry contract
(``server_cluster._common.routers.jobs``): submit → ``RunAccepted``
(``already_running: true`` = a live run of the same tag — adopt it,
poll, spawn nothing), ``GET /jobs/status?tags=`` to the exit (exit code
0 — or 10, the heartbeat-side ``EXIT_ALREADY_RUNNING`` dedupe — is ok;
any other code failed, and ``GET /jobs/result`` supplies the log tail
for the step's detail). A tag that goes UNKNOWN mid-poll (the area
server restarted and wiped its in-memory registry) fails the step as a
lost run — the NEXT pass recomputes it (archive mode is idempotent: a
completed repair's comparison plans nothing). A step that outlives its
wait cap (24 h default, ``MAINTAINER_ARCHIVE_STEP_TIMEOUT_S``) ABORTS
the pass: the child keeps running detached (the cap never signals
children, the pipeline's wait-cap semantics), the state file stays as
the worklist, and the next manual POST adopts the live child by tag and
continues from there — a wait-capped pass is never re-driven BLIND.

STATE: ``server_cluster/_state/archive_repair.json`` — the full step
list with per-step outcome, written after every step (the pipeline's
``ChainState`` shape). A clean pass deletes it; a failed or aborted
pass keeps it with ``ended`` set — the next POST with an ENDED record
starts a FRESH pass (a failed step's repair IS the next pass's work,
and the plan may have moved with the tiers), while an INTERRUPTED one
(``ended`` unset — the maintainer died mid-pass) is resumed from its
first non-terminal step by this job's startup hook (and by the next
POST). A stale record (older than 36 h) is dropped, like the
pipeline's.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field

from _common.internal_request import InternalRequestError, request_json
from server_cluster._common.catalog import owns
from server_cluster._common.config import ClusterConfig
from server_cluster.maintainer.jobs import JobResult, MaintenanceJob
from server_cluster.maintainer.pipeline import NightlyPipelineJob, \
    trading_day_at

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

# The tiers the plan walks, in chain order (the daily band first, then
# the non-daily band — NIGHTLY_CHAIN's relative order restricted to the
# tiers that carry builds./analysis. steps). Each is read straight off
# scripts/orchestration/<tier>.json — the step scripts + args are THE
# tier's own, never a copy.
PLAN_TIERS: tuple[str, ...] = (
    "builds_daily",
    "news_daily",
    "analysis_daily",
    "builds_semiannually",
    "builds_once",
    "builds_monthly",
    "analysis_weekly",
    "analysis_monthly",
)

# A step is included when its script starts with one of these — the
# --archive mode's declared surfaces (_common.archive_compare). text.*
# declares no --archive; downloads.* are the comparison's SOURCE side.
STEP_PREFIXES: tuple[str, ...] = ("builds.", "analysis.")

# The run-mode conflicts (validate_archive_mode exits 2): a tier step
# carrying either is skipped — none does today, the filter is the guard.
CONFLICT_TOKENS: tuple[str, ...] = ("--force", "--date")

# The wire contract's token charset (server_cluster._common.routers.jobs
# validate_args) — a tier arg outside it cannot ride POST /jobs/run.
_ARG_TOKEN_OK = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.:,=@+-")
MAX_ARG_TOKENS = 64

_ORCHESTRATION_DIR = Path(__file__).resolve().parents[2] / "scripts" / \
    "orchestration"
_STATE_DIR = Path(__file__).resolve().parents[1] / "_state"
_STATE_FILE = _STATE_DIR / "archive_repair.json"

_POLL_S = 30.0
_START_TIMEOUT_S = 60.0
# An unknown-tag read right after the ack is a restart race, not a
# verdict — this many consecutive unknown reads (poll every _POLL_S)
# before the step is declared lost.
_UNKNOWN_READS_MAX = 5

_STEP_TIMEOUT_ENV = "MAINTAINER_ARCHIVE_STEP_TIMEOUT_S"
_DEFAULT_STEP_TIMEOUT_S = 24 * 3600.0

# The no-new-spawn window before the nightly chain's fire (the yield):
# a child started inside it would still be running when the chain's own
# GPU work begins.
_CHAIN_YIELD_WINDOW = timedelta(minutes=90)

# A pass record older than this is stale on startup resume (the
# pipeline's _PASS_MAX_AGE_S value — after midnight included, a long
# repair pass legitimately crosses it).
_PASS_MAX_AGE_S = 36 * 3600.0

AUDIT_SERVICE = "server_cluster.maintainer.archive_repair"

# Per-step terminal states.
STATE_PENDING = "pending"
STATE_RUNNING = "running"
STATE_OK = "ok"
STATE_FAILED = "failed"
STATE_CAPPED = "capped"
_TERMINAL_STATES = frozenset({STATE_OK, STATE_FAILED, STATE_CAPPED})

# Registry exit codes that count as a good step exit: 0, and 10 — the
# heartbeat-side EXIT_ALREADY_RUNNING dedupe (a deduped OK, not a
# failure; the skill's service-run-trigger contract).
_OK_EXIT_CODES = frozenset({0, 10})


class ArchiveRepairStep(BaseModel):
    """One planned (and later, decided) archive run — the tier step's
    identity plus its owning area, and after the pass the run's
    outcome. ``args`` is the tier file's own argv; ``--archive`` rides
    at send time (kept off the model so the record shows the BLESSED
    argv it was built from)."""

    tier: str
    script: str
    args: list[str] = Field(default_factory=list)
    tag: str
    area: str
    state: str = STATE_PENDING
    exit_code: int | None = None
    detail: str = ""

    def argv(self) -> list[str]:
        """The child's full argv payload: the tier args verbatim, then
        the archive mode token."""
        return [*self.args, "--archive"]


class ArchiveRepairState(BaseModel):
    """The on-disk pass record — the step list with per-step outcomes,
    written after every step. ``ended`` None = in flight / interrupted
    (the resume's charge); ``ok`` deletes the file, ``failed`` /
    ``aborted`` keep it as the next pass's reference."""

    started_at: str = Field(description="China-local ISO timestamp.")
    ended: str | None = None
    steps: list[ArchiveRepairStep] = Field(default_factory=list)


class ArchiveRepairPlanResponse(BaseModel):
    """GET /archive-repair/plan — the resolved plan echo (the dry-run
    view): every included step with its area and full argv, plus what
    was skipped and why."""

    steps: list[ArchiveRepairStep] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list,
                               description="One line per skipped tier "
                               "step (script + reason).")


class ArchiveRepairStateResponse(BaseModel):
    """GET /archive-repair/state — the live progress face: whether a
    pass is running now and the persisted record (absent after a clean
    pass or before the first one)."""

    running: bool
    present: bool = Field(description="A pass record exists on disk.")
    state: ArchiveRepairState | None = None


class ArchiveRepairJob(MaintenanceJob):
    """The archive-mode repair pass — one on-demand serial walk of the
    tiers' builds./analysis. steps, each run ``<tier args> --archive``
    through its owning area server (the user-directed 2026-12-17
    trigger). Shares the pipeline instance for the chain hold (the ONE
    reading of a live chain pass), never touches the chain lock — the
    pass yields BETWEEN steps to a running / imminent chain instead of
    holding anything."""

    name = "archive_repair"
    scheduled = False
    """On-demand only: never fires, never joins the startup catch-up —
    the nightly chain's steps stay plain incremental and the archive
    pass runs when an operator POSTs it (the maintenance panel's run
    button)."""
    lane = "orchestration"
    audit_service = AUDIT_SERVICE
    catch_up_priority = 30
    description = ("On-demand archive repair: walk the orchestration "
                   "tiers' builds./analysis. steps in chain order and "
                   "run each with --archive (the full-history "
                   "source-vs-DB repair of _common.archive_compare) "
                   "through its owning area server — serially, yielding "
                   "between steps to the nightly chain. Never scheduled; "
                   "state at server_cluster/_state/archive_repair.json.")

    def __init__(self, pipeline: NightlyPipelineJob) -> None:
        super().__init__()
        self._pipeline = pipeline
        # The pass lock: one pass at a time (a second POST refuses —
        # two walkers would race the same state file and double-spawn
        # children).
        self._pass_lock = threading.Lock()
        # The area map, loaded once (cluster_config.json's port
        # overrides included): name → (prefixes, base url).
        self._areas: dict[str, tuple[list[str], str]] = {
            name: (cfg.module_prefixes, f"http://{cfg.host}:{cfg.port}")
            for name, cfg in ClusterConfig.load().areas.items()
        }

    # ------------------------------------------------------------------
    # the plan
    # ------------------------------------------------------------------
    def build_plan(self) -> ArchiveRepairPlanResponse:
        """The resolved plan: every builds./analysis. step of the plan
        tiers, in tier order, with its owning area + registry tag, plus
        one line per skipped step. The tier files are read per call —
        the echo is always what a pass WOULD run now."""
        steps: list[ArchiveRepairStep] = []
        skipped: list[str] = []
        seen: set[tuple[str, tuple[str, ...]]] = set()
        for tier in PLAN_TIERS:
            for script, args in self._tier_steps(tier):
                if not script.startswith(STEP_PREFIXES):
                    skipped.append(f"{tier}: {script} — not a "
                                   f"builds./analysis. step")
                    continue
                conflicts = [t for t in CONFLICT_TOKENS if t in args]
                if conflicts:
                    skipped.append(
                        f"{tier}: {script} — run-mode conflict "
                        f"({' and '.join(conflicts)} vs --archive)")
                    continue
                bad = [t for t in args
                       if not t or any(c not in _ARG_TOKEN_OK for c in t)]
                if bad:
                    skipped.append(
                        f"{tier}: {script} — arg token(s) outside the "
                        f"wire charset: {bad!r}")
                    continue
                if len(args) + 1 > MAX_ARG_TOKENS:
                    skipped.append(f"{tier}: {script} — too many tokens "
                                   f"for the wire contract")
                    continue
                key = (script, tuple(args))
                if key in seen:
                    skipped.append(f"{tier}: {script} — duplicate of an "
                                   f"earlier step (same args)")
                    continue
                seen.add(key)
                area = self._area_for(script)
                if area is None:
                    skipped.append(f"{tier}: {script} — no area owns "
                                   f"the module")
                    continue
                steps.append(ArchiveRepairStep(
                    tier=tier, script=script, args=list(args),
                    tag=f"archive-repair:{script}:{len(steps) + 1}",
                    area=area))
        return ArchiveRepairPlanResponse(steps=steps, skipped=skipped)

    @staticmethod
    def _tier_steps(tier: str) -> list[tuple[str, list[str]]]:
        """A tier file's (script, args) pairs in step order; an
        unreadable file is no steps (logged — the plan echo shows the
        gap)."""
        try:
            doc = json.loads(
                (_ORCHESTRATION_DIR / f"{tier}.json").read_text(
                    encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("archive repair: tier file %s unreadable: %r",
                           tier, exc)
            return []
        return [(str(step.get("script")), [str(a) for a in
                                           step.get("args", [])])
                for step in doc.values() if isinstance(step, dict)]

    def _area_for(self, module: str) -> str | None:
        """The area whose dotted prefixes own ``module`` — None when no
        area does (the plan echo reports it; the run would be refused
        403)."""
        for name, (prefixes, _url) in self._areas.items():
            if owns(prefixes, module):
                return name
        return None

    def _base_url(self, area: str) -> str:
        """The area server's loopback base url — the plan build never
        names an area the map lacks, so the miss is a dead branch kept
        only to keep the signature total."""
        entry = self._areas.get(area)
        if entry is None:
            raise RuntimeError(f"no cluster area named {area!r}")
        return entry[1]

    # ------------------------------------------------------------------
    # the holds
    # ------------------------------------------------------------------
    def catch_up_hold(self) -> str | None:
        """The startup catch-up stands aside while the nightly chain is
        running / resuming — the same reading the backfill job takes
        (this pass's children are GPU builds; a chain pass owns the
        window)."""
        last = self._pipeline.last_pass()
        if last.running or (last.exists and last.ended is None):
            return ("the nightly chain is running / resuming — the "
                    "archive repair pass yields to it")
        return None

    def _chain_hold_now(self) -> str | None:
        """Why no next child may spawn right now (None = clear): the
        :meth:`catch_up_hold` reading, plus the pre-fire window —
        inside the yield window before the chain's fire time on a
        trading day, the next spawn would still be running when the
        chain's GPU work begins."""
        hold = self.catch_up_hold()
        if hold is not None:
            return hold
        fire = self._next_chain_fire()
        if fire is None:
            return None
        now = datetime.now(CHINA_TZ)
        if now >= fire - _CHAIN_YIELD_WINDOW:
            return (f"within {_CHAIN_YIELD_WINDOW} of the nightly "
                    f"chain fire ({fire.isoformat(timespec='minutes')})")
        return None

    def _next_chain_fire(self) -> datetime | None:
        """The chain's next fire instant (China local) — None when that
        date is not a trading day (the pass skips non-trading days) or
        the fire time cannot be read."""
        fire_at = getattr(self._pipeline, "fire_at", None) or "21:00"
        try:
            hh, mm = (int(part) for part in str(fire_at).split(":"))
        except ValueError:
            return None
        now = datetime.now(CHINA_TZ)
        fire = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if now >= fire:
            fire += timedelta(days=1)
        return fire if trading_day_at(fire) else None

    def _yield_to_chain(self) -> None:
        """Sleep-poll until no chain hold stands (the between-step
        yield). A state change is logged once, not per poll."""
        announced: str | None = None
        while True:
            hold = self._chain_hold_now()
            if hold is None:
                if announced is not None:
                    logger.info("archive repair: yield lifted (%s "
                                "cleared)", announced)
                return
            if hold != announced:
                logger.warning("archive repair: yielding — %s", hold)
                announced = hold
            time.sleep(_POLL_S)

    # ------------------------------------------------------------------
    # the pass
    # ------------------------------------------------------------------
    def _run(self) -> tuple[list[str], str]:
        if not self._pass_lock.acquire(blocking=False):
            raise RuntimeError("an archive repair pass is already "
                               "running (the state face GET "
                               "/archive-repair/state shows progress)")
        try:
            return self._pass()
        finally:
            self._pass_lock.release()

    def _pass(self) -> tuple[list[str], str]:
        state = self._resume_state()
        if state is None:
            plan = self.build_plan()
            state = ArchiveRepairState(
                started_at=datetime.now(CHINA_TZ).isoformat(),
                steps=plan.steps)
            self._write_state(state)
            logger.info("archive repair: pass over %d step(s) (%d tier "
                        "step(s) skipped)", len(state.steps),
                        len(plan.skipped))
        else:
            logger.info("archive repair: resuming interrupted pass from "
                        "%s — %d step(s) remaining",
                        state.started_at,
                        sum(1 for s in state.steps
                            if s.state not in _TERMINAL_STATES))
        capped = 0
        for step in state.steps:
            if step.state in _TERMINAL_STATES:
                continue
            self._yield_to_chain()
            step.state = STATE_RUNNING
            step.detail = ""
            step.exit_code = None
            self._write_state(state)
            self._drive(step)
            self._write_state(state)
            logger.info("archive repair: %s -> %s (exit %s)",
                        step.tag, step.state, step.exit_code)
            if step.state == STATE_CAPPED:
                capped += 1
                break  # abort: the detached child owns the GPU; the
                       # next POST adopts it by tag and continues
        failed = [s for s in state.steps if s.state == STATE_FAILED]
        decided = sum(1 for s in state.steps
                      if s.state in _TERMINAL_STATES)
        if capped:
            state.ended = "aborted"
            self._write_state(state)
            detail = (f"archive repair ABORTED on a step's wait cap — "
                      f"{decided} of {len(state.steps)} step(s) decided, "
                      f"{len(failed)} failed, "
                      f"{len(state.steps) - decided} pending; the capped "
                      f"child keeps running (the next run adopts it by "
                      f"tag and continues)")
        elif failed:
            state.ended = "failed"
            self._write_state(state)
            names = ", ".join(s.script for s in failed[:6])
            more = "" if len(failed) <= 6 else f" (+{len(failed) - 6})"
            detail = (f"archive repair finished with failures — "
                      f"{len(state.steps)} step(s), {len(failed)} "
                      f"failed ({names}{more}); the record stays as "
                      f"the next pass's reference")
        else:
            self._clear_state()
            state.ended = "ok"
            detail = (f"archive repair finished clean — "
                      f"{len(state.steps)} step(s) ok")
        return [], detail

    def _resume_state(self) -> ArchiveRepairState | None:
        """The interrupted pass to resume (``ended`` unset, young
        enough) — None when a fresh pass should start (no record, an
        ENDED record, or a stale one)."""
        record = self._read_state()
        if record is None:
            return None
        if record.ended is not None:
            return None
        try:
            started = datetime.fromisoformat(record.started_at)
        except ValueError:
            return None
        if started.tzinfo is None:
            started = started.replace(tzinfo=CHINA_TZ)
        age_s = (datetime.now(CHINA_TZ) - started).total_seconds()
        if age_s > _PASS_MAX_AGE_S:
            logger.warning("archive repair: dropping stale pass state "
                           "from %s", record.started_at)
            self._clear_state()
            return None
        return record

    def _drive(self, step: ArchiveRepairStep) -> None:
        """One step end-to-end: submit (adopting a live run of the same
        tag), poll to the exit, decide the step. Never raises — every
        outcome lands on the step."""
        url = self._base_url(step.area)
        try:
            accepted = request_json(
                "POST", f"{url}/jobs/run",
                {"module": step.script, "args": step.argv(),
                 "tag": step.tag},
                timeout_s=_START_TIMEOUT_S)
        except InternalRequestError as exc:
            step.state = STATE_FAILED
            step.detail = f"submit failed: {exc}"
            return
        if accepted.get("already_running"):
            logger.info("archive repair: %s already in flight — "
                        "adopting", step.tag)
        step.exit_code, step.detail, ended = self._poll_to_exit(
            url, step.tag)
        if ended == "capped":
            step.state = STATE_CAPPED
        else:  # "exit" | "lost" — decided by the exit code (None = the
               # lost run / poll failure: a failed step, not a cap).
            step.state = (STATE_OK if step.exit_code in _OK_EXIT_CODES
                          else STATE_FAILED)

    def _poll_to_exit(self, url: str,
                      tag: str) -> tuple[int | None, str, str]:
        """Poll ``GET /jobs/status`` until the run ends; (exit_code,
        detail, ended) where ``ended`` is ``exit`` (the registry's own
        verdict), ``lost`` (the tag no longer known — the area restart
        wiped it) or ``capped`` (the step outlived its wait cap)."""
        budget_s = self._step_timeout_s()
        last_tick = time.monotonic()
        unknown_reads = 0
        while True:
            try:
                doc = self._status(url, tag)
            except InternalRequestError as exc:
                # Transport-level: the area server is restarting under
                # its supervisor — ride it out within the cap.
                logger.warning("archive repair: %s status poll failed "
                               "(%r) — retrying", tag, exc)
                unknown_reads += 1
                if unknown_reads > _UNKNOWN_READS_MAX * 4:
                    return None, f"status polls keep failing: {exc}", \
                        "lost"
                time.sleep(_POLL_S)
                continue
            entry = doc.get("statuses", {}).get(tag) or {}
            if not entry.get("known"):
                unknown_reads += 1
                if unknown_reads > _UNKNOWN_READS_MAX:
                    return None, ("run lost — the area registry no "
                                  "longer knows the tag (an area "
                                  "restart wiped it); the next pass "
                                  "recomputes it"), "lost"
            else:
                unknown_reads = 0
                if not entry.get("running"):
                    code = entry.get("exit_code")
                    exit_code = int(code) if isinstance(code, int) else None
                    if exit_code is None or exit_code in _OK_EXIT_CODES:
                        return (exit_code if exit_code is not None
                                else 0), "", "exit"
                    return exit_code, self._failure_detail(url, tag), \
                        "exit"
            now = time.monotonic()
            budget_s -= now - last_tick
            last_tick = now
            if budget_s <= 0.0:
                return None, (f"still running after "
                              f"{self._step_timeout_s():.0f}s wait cap — "
                              f"the child keeps running detached; the "
                              f"next run adopts it by tag"), "capped"
            time.sleep(_POLL_S)

    @staticmethod
    def _status(url: str, tag: str) -> dict:
        """One status read — request_json with the query string built
        here (the helper takes no params)."""
        return request_json("GET",
                            f"{url}/jobs/status?tags={tag}",
                            timeout_s=_START_TIMEOUT_S)

    def _failure_detail(self, url: str, tag: str) -> str:
        """The failed run's log tail (bounded server-side) for the
        step's detail — best-effort, a failed read is no detail."""
        try:
            result = request_json("GET", f"{url}/jobs/result?tag={tag}",
                                  timeout_s=_START_TIMEOUT_S)
        except InternalRequestError:
            return ""
        tail = result.get("stdout") or result.get("stderr") or ""
        if isinstance(tail, list):
            tail = "\n".join(str(line) for line in tail)
        return str(tail).strip().splitlines()[-1][:300] \
            if str(tail).strip() else ""

    @staticmethod
    def _step_timeout_s() -> float:
        raw = os.environ.get(_STEP_TIMEOUT_ENV)
        try:
            return float(raw) if raw else _DEFAULT_STEP_TIMEOUT_S
        except ValueError:
            return _DEFAULT_STEP_TIMEOUT_S

    # ------------------------------------------------------------------
    # state IO + the startup hook
    # ------------------------------------------------------------------
    def _write_state(self, state: ArchiveRepairState) -> None:
        try:
            _STATE_DIR.mkdir(parents=True, exist_ok=True)
            _STATE_FILE.write_text(
                json.dumps(state.model_dump(), indent=2) + "\n",
                encoding="utf-8")
        except OSError as exc:
            logger.warning("archive repair state write failed: %s", exc)

    @staticmethod
    def _clear_state() -> None:
        try:
            _STATE_FILE.unlink(missing_ok=True)
        except OSError as exc:
            logger.warning("archive repair state clear failed: %s", exc)

    @staticmethod
    def _read_state() -> ArchiveRepairState | None:
        try:
            doc = json.loads(_STATE_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        try:
            return ArchiveRepairState.model_validate(doc)
        except ValueError:
            return None

    def resume_if_incomplete(self) -> None:
        """Startup hook: continue an INTERRUPTED pass (``ended`` unset,
        younger than the stale window) from its first non-terminal step
        on a daemon thread — the maintainer died mid-pass and the
        remaining children owe their runs. An ENDED record is NOT
        startup's: a failed pass is the next POST's fresh pass, an
        aborted one (a wait cap) must not be re-driven blind — the
        operator's next POST adopts the live child by tag and
        continues."""
        record = self._read_state()
        if record is None or record.ended is not None:
            return
        try:
            started = datetime.fromisoformat(record.started_at)
        except ValueError:
            return
        if started.tzinfo is None:
            started = started.replace(tzinfo=CHINA_TZ)
        if (datetime.now(CHINA_TZ) - started).total_seconds() > \
                _PASS_MAX_AGE_S:
            logger.warning("archive repair: dropping stale pass state "
                           "from %s", record.started_at)
            self._clear_state()
            return
        remaining = sum(1 for s in record.steps
                        if s.state not in _TERMINAL_STATES)
        if not remaining:
            self._clear_state()
            return
        logger.info("archive repair: resuming interrupted pass — %d "
                    "step(s) remaining", remaining)
        threading.Thread(target=self._resumed_pass,
                         name="cluster-maintainer-archive-repair-resume",
                         daemon=True).start()

    def _resumed_pass(self) -> None:
        try:
            result = self.run()
            logger.info("archive repair resumed pass: %s (ok=%s)",
                        result.detail, result.ok)
        except Exception:  # noqa: BLE001 — the thread reports only
            logger.exception("archive repair resumed pass failed")

    # ------------------------------------------------------------------
    # the read faces (the app's GET endpoints)
    # ------------------------------------------------------------------
    def plan_face(self) -> ArchiveRepairPlanResponse:
        """The plan echo for GET /archive-repair/plan."""
        return self.build_plan()

    def state_face(self) -> ArchiveRepairStateResponse:
        """The progress face for GET /archive-repair/state."""
        return ArchiveRepairStateResponse(
            running=self.running_since is not None,
            present=_STATE_FILE.exists(),
            state=self._read_state())
