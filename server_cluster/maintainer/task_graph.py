"""server_cluster.maintainer.task_graph — the orchestration TASK graph.

THE UNIT OF ORCHESTRATION IS THE TASK, NOT THE TIER FILE (2026-12-13,
user-directed "in service config to consolidate orchestration, every
service config orchestration of a task besides a start time, also has a
dependent_prev_task field, that on all data loaded shall start").

Until this module the nightly chain drove whole tier FILES in a fixed
positional order behind ONE global lock, and the proactive queue driver
re-ran a whole tier file whenever ANY of its tasks was outstanding.
Three failures followed, all read off the 2026-12-08..13 audit trail:

- ONE outstanding task re-ran its WHOLE tier: 2026-12-11 the driver
  logged "1 outstanding due download task(s): downloads.index.csindex
  price" and started downloads_daily — 12 times that afternoon, 16 to
  24 unrelated steps re-spawned per drive, because a run is refused per
  FILE (409) while any of its steps is in flight (one 3-hour sweep
  vetoed its tier for three hours).
- A resumed pass whose remaining tiers were news / analysis / strategy
  held the chain lock from 15:15; the next 21:00 fire was refused ("a
  chain pass is already running") and NO download ran that day — the
  SSE snapshot endpoint serves TODAY's snapshot only, so 2026-12-08
  stayed a permanent hole (etf.sse.trend / index.sse.trend /
  options.sse.price "to fetch 1 session" in the to-run queue since).
- While ANY chain pass ran, the proactive driver stood down and the
  whole maintenance queue was held: one 8-hour LLM build
  (builds.text.macro_news) froze every download, the 07:00 data check
  and the 07:15 backfill.

THE GRAPH: a task is one (tier, service) pair — every step of that
service in that tier file (a service's steps share ONE arrangement
verdict, so they run as one unit: strategy.singleton_trading's six
steps, analysis.volatility's two). WHAT must be loaded before a task
starts is its service_config ``dependent_prev_task``
(:func:`_common.service_heartbeat.dependent_prev_task_for`) plus the
tier file's own ``after`` ordering of its steps; WHEN it may start is
its ``start_time`` (:mod:`server_cluster.maintainer.task_driver` — the
readiness rule, the priority start and the drive loop). Entries name
tasks by service name, by rooted dotted prefix (``downloads.stock`` =
everything under it — the parallel-services vocabulary) or by a bare
TIER name (``downloads_daily`` = every task of that tier file), so a
build says ``["downloads_daily"]`` for "the full daily downloads"
(user-directed 2026-12-13 "check daily task downloads must be of
higher priority, for many tasks are dependent on full daily downloads").

THE UNIVERSE of a pass is its tiers' tasks plus the closure of their
dependencies: a dependency naming a task outside the pass's tiers is
PULLED IN (a resumed [news, analysis, strategy] pass therefore repairs
the outstanding daily downloads its analysis waits on, instead of
refusing the day's fire). Only DAILY tasks (and the always-live
residents riding a tier step) take part — a non-daily task never gates
a daily one (user-directed 2026-12-11 "non-daily task do not block
daily tasks"): such a dependency is vacuous.

Start order (the graph's :meth:`TaskGraph.order_key`): band — the DAILY
DOWNLOADS first (``downloads.*``), then every other daily task, then
whatever is not daily (which the daily driver never starts) — then the
service_config ``priority`` descending, then the chain's tier order and
the step number (today's documented nightly order, preserved as the
tie-break).

Fail-soft like every config read: an entry naming no task is dropped
with a caution (never a hold), and a dependency CYCLE loses its
back-edge with a caution — a config problem must not wedge the night.
"""
from __future__ import annotations

import json
import logging
import re
from collections import deque
from pathlib import Path

from pydantic import BaseModel, Field

from _common.caution_log import record_service_error
from _common.service_heartbeat import (DEFAULT_RESOURCE_CLASS,
                                       dependent_prev_task_for, freq_for,
                                       is_resident_for, priority_for,
                                       resource_class_for,
                                       start_time_in_config)

logger = logging.getLogger(__name__)

_REPO_ROOT = Path(__file__).resolve().parents[2]
ORCHESTRATION_DIR = _REPO_ROOT / "scripts" / "orchestration"

_CAUTION_SERVICE = "server_cluster.maintainer"

IO_RESOURCE_CLASS = "io"

DAILY = "daily"
"""The only freq the dependency rule binds (daily tasks gate daily
tasks; everything else is vacuous)."""

DOWNLOADS_PREFIX = "downloads."

BAND_DAILY_DOWNLOAD = 0
BAND_DAILY = 1
BAND_NEVER_STARTED = 2

_CLOCK_RE = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class TierFileError(ValueError):
    """An orchestration tier file under scripts/orchestration/ that
    cannot be read as a plan (missing, malformed JSON, a step without a
    script, a bad ``after`` / ``not_before``)."""


class StepSpec(BaseModel):
    """One step of a tier file — what the monitor's runner needs to
    spawn it (the plan's step, mirrored here so the maintainer reads
    the same file the runner does)."""

    num: str
    script: str
    args: list[str] = Field(default_factory=list)
    src_host: str | None = None
    not_before: str | None = None
    after: tuple[str, ...] = ()


class TaskSpec(BaseModel):
    """One orchestrated task: a service's every step in one tier file.
    The service-level attributes come from its service_config entry."""

    service: str
    tier: str
    steps: list[StepSpec]
    freq: str | None = Field(description="The service_config freq; None "
                          "for a resident.")
    is_resident: bool = False
    priority: int = 0
    start_time: str | None = None
    dep_entries: tuple[str, ...] = Field(
        default=(), description="The service_config dependent_prev_task "
                                "entries, as written.")
    tier_after: tuple[str, ...] = Field(
        default=(), description="The tier file's own ``after`` scripts "
                                "across the task's steps.")
    resource_class: str = Field(
        default=DEFAULT_RESOURCE_CLASS, description="The service_config "
        "resource_class (io | sampler | host | gpu; absent = gpu).")

    @property
    def step_nums(self) -> tuple[str, ...]:
        return tuple(step.num for step in self.steps)

    @property
    def holds_machine_slot(self) -> bool:
        """Whether the task occupies the machine's SERIAL slot (RAM /
        VRAM / DB-write bound — the gpu class, the default). An
        ``io``-class non-download task (the cloud-LLM news builds:
        API-bound for hours, ~no GPU / RAM) has its own small pool, so
        the data stages never queue behind it."""
        return self.resource_class != IO_RESOURCE_CLASS

    @property
    def src_hosts(self) -> frozenset[str]:
        """The step's source host groups (empty for a serial step)."""
        return frozenset(step.src_host for step in self.steps
                         if step.src_host)

    @property
    def is_download(self) -> bool:
        return self.service.startswith(DOWNLOADS_PREFIX)

    @property
    def is_daily(self) -> bool:
        return self.freq == DAILY

    @property
    def is_daily_download(self) -> bool:
        """A download on the daily rule — freq daily, or the always-live
        stream poller riding a tier step (it has no freq but is spawned
        every arranged pass)."""
        return self.is_download and (self.is_daily or self.is_resident)

    @property
    def stage(self) -> str:
        """The run-order stage — the service name's first segment
        (downloads / builds / analysis / strategy …)."""
        return self.service.split(".")[0]


def tier_names() -> list[str]:
    """Every tier file stem under scripts/orchestration/, sorted."""
    return sorted(p.stem for p in ORCHESTRATION_DIR.glob("*.json"))


def read_tier(tier: str) -> list[StepSpec]:
    """One tier file's steps in step order (the same validation the
    monitor's runner applies at plan time — a bad file fails the pass
    fast here instead of at the runner)."""
    if not tier or "/" in tier or "\\" in tier or ".." in tier:
        raise TierFileError(f"orchestration tier {tier!r} must be a bare "
                            "name under scripts/orchestration/")
    path = ORCHESTRATION_DIR / f"{tier}.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise TierFileError(f"no orchestration file at {path}") from exc
    except (OSError, ValueError) as exc:
        raise TierFileError(f"orchestration file {path} unreadable: "
                            f"{exc}") from exc
    if not isinstance(doc, dict):
        raise TierFileError(f"orchestration file {path}: not a JSON object")
    try:
        nums = sorted(doc, key=int)
    except (TypeError, ValueError) as exc:
        raise TierFileError(f"orchestration file {path}: step keys must "
                            f"be integers") from exc
    known = frozenset(str(step.get("script")) for step in doc.values()
                      if isinstance(step, dict))
    steps: list[StepSpec] = []
    for num in nums:
        raw = doc[num]
        if not isinstance(raw, dict) or not isinstance(raw.get("script"), str) \
                or not raw["script"]:
            raise TierFileError(f"orchestration file {path} step {num}: a "
                                "step needs a string 'script'")
        args = raw.get("args", [])
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            raise TierFileError(f"orchestration file {path} step {num}: "
                                "'args' must be a list of strings")
        src_host = raw.get("src_host")
        if src_host is not None and not isinstance(src_host, str):
            raise TierFileError(f"orchestration file {path} step {num}: "
                                "'src_host' must be a string")
        after = raw.get("after", [])
        if (not isinstance(after, list)
                or not all(isinstance(a, str) and a for a in after)):
            raise TierFileError(f"orchestration file {path} step {num}: "
                                "'after' must be a list of step scripts")
        outside = [a for a in after if a not in known]
        if outside:
            raise TierFileError(f"orchestration file {path} step {num}: "
                                f"'after' names step(s) outside the tier "
                                f"file: {outside}")
        gate = raw.get("not_before")
        if gate is not None and (not isinstance(gate, str)
                                 or _CLOCK_RE.fullmatch(gate) is None):
            raise TierFileError(f"orchestration file {path} step {num}: "
                                f"'not_before' must be 'HH:MM' Asia/"
                                f"Shanghai, got {gate!r}")
        steps.append(StepSpec(num=str(num), script=raw["script"],
                              args=[str(a) for a in args],
                              src_host=src_host, not_before=gate,
                              after=tuple(after)))
    return steps


def _step_sort_key(step: StepSpec) -> int:
    """A step's numeric order within its tier file."""
    return int(step.num)


def tier_services(tier: str) -> frozenset[str]:
    """The service names a tier file's steps name (fail-soft: an
    unreadable tier names nothing)."""
    try:
        return frozenset(step.script for step in read_tier(tier))
    except TierFileError:
        return frozenset()


class TaskGraph:
    """The task universe of one pass and its dependency graph.

    Built with :meth:`TaskGraph.load` (never constructed by hand):
    ``tiers`` are the pass's own tier files, ``chain_order`` the
    canonical chain (the tie-break of the start order — the caller
    passes it, so this module imports nothing from the pipeline job).
    """

    def __init__(self, tasks: dict[str, TaskSpec],
                 pass_tiers: list[str],
                 chain_order: list[str]) -> None:
        self.tasks: dict[str, TaskSpec] = dict(tasks)
        self.pass_tiers: list[str] = list(pass_tiers)
        self.tiers: list[str] = list(pass_tiers) + [
            tier for tier in
            sorted({t.tier for t in self.tasks.values()})
            if tier not in pass_tiers]
        self._chain_order = list(chain_order)
        self._tier_rank = {tier: index for index, tier in enumerate(
            self.tiers)}
        # service -> the tasks it waits on (resolved into the universe)
        self.deps: dict[str, frozenset[str]] = {}
        # the config problems the graph survived (cautioned, never held)
        self.unresolved: dict[str, tuple[str, ...]] = {}
        self.cycles: list[tuple[str, str]] = []

    # ------------------------------------------------------------------
    # build
    # ------------------------------------------------------------------

    @classmethod
    def load(cls, tiers: list[str], chain_order: list[str]) -> "TaskGraph":
        """The pass's graph: ``tiers``' tasks plus the closure of their
        dependencies (daily tasks and tier-riding residents only — a
        non-daily dependency is vacuous), with cycles broken."""
        inventory = cls._inventory(chain_order)
        tasks: dict[str, TaskSpec] = {}
        pass_tiers = [t for t in chain_order if t in tiers] + [
            t for t in tiers if t not in chain_order]

        def add(service: str, tier: str) -> None:
            if service in tasks:
                return
            steps = [s for s in read_tier(tier) if s.script == service]
            tasks[service] = cls._spec(service, tier, steps)

        for tier in pass_tiers:
            for service in dict.fromkeys(
                    s.script for s in read_tier(tier)):
                add(service, tier)
        queue = deque(tasks.values())
        while queue:
            task = queue.popleft()
            for name in cls._resolve(task.dep_entries + task.tier_after,
                                     inventory):
                if name in tasks or name not in inventory:
                    continue
                tier, freq, resident = inventory[name]
                if freq != DAILY and not resident:
                    continue  # a non-daily task never gates a daily one
                add(name, tier)
                queue.append(tasks[name])
        graph = cls(tasks, pass_tiers, chain_order)
        graph._link(inventory)
        return graph

    @staticmethod
    def _spec(service: str, tier: str, steps: list[StepSpec]) -> TaskSpec:
        return TaskSpec(
            service=service, tier=tier, steps=steps,
            freq=freq_for(service), is_resident=is_resident_for(service),
            priority=priority_for(service),
            start_time=start_time_in_config(service),
            dep_entries=dependent_prev_task_for(service),
            tier_after=tuple(dict.fromkeys(
                dep for step in steps for dep in step.after)),
            resource_class=resource_class_for(service))

    @staticmethod
    def _inventory(chain_order: list[str]
                   ) -> dict[str, tuple[str, str | None, bool]]:
        """Every orchestrated service over every tier file →
        (its canonical tier, its freq, is_resident). The canonical tier
        is the first in chain order (a service riding two tiers —
        downloads.macro.gold_silver in downloads_daily and crypto_daily
        — is driven under its chain tier)."""
        by_service: dict[str, list[str]] = {}
        for tier in chain_order + [t for t in tier_names()
                                   if t not in chain_order]:
            try:
                steps = read_tier(tier)
            except TierFileError as exc:
                logger.warning("task graph: tier %s unreadable — %s",
                               tier, exc)
                continue
            for service in dict.fromkeys(s.script for s in steps):
                by_service.setdefault(service, []).append(tier)
        return {service: (tiers[0], freq_for(service),
                          is_resident_for(service))
                for service, tiers in by_service.items()}

    @staticmethod
    def _resolve(entries: tuple[str, ...],
                 inventory: dict[str, tuple[str, str | None, bool]]
                 ) -> frozenset[str]:
        """The service names one task's entries name: a bare entry is a
        TIER (every service of that tier file); a dotted entry that IS a
        service name means that service ALONE (``builds.text`` is the
        text loader, never the ``builds.text.*_news`` QA builds beside
        it — reading it as a prefix made each QA build depend on itself
        and its siblings); only an entry that is no service is a rooted
        dotted PREFIX of service names (``downloads.stock`` = everything
        under it)."""
        names: set[str] = set()
        for entry in entries:
            if "." not in entry:
                names.update(tier_services(entry))
            elif entry in inventory:
                names.add(entry)
            else:
                names.update(service for service in inventory
                             if service.startswith(entry + "."))
        return frozenset(names)

    def _link(self, inventory: dict[str, tuple[str, str | None, bool]]
              ) -> None:
        """Resolve every task's dependencies into the universe, caution
        the entries that name nothing, and break the cycles."""
        for service, task in self.tasks.items():
            named = self._resolve(task.dep_entries + task.tier_after,
                                  inventory)
            self.deps[service] = frozenset(named) & self.tasks.keys()
            missing = tuple(entry for entry in task.dep_entries
                            if not self._resolve((entry,), inventory))
            if missing:
                self.unresolved[service] = missing
        for service, missing in self.unresolved.items():
            logger.warning("task graph: %s depends on task(s) that "
                           "match no orchestrated service — ignored: %s",
                           service, " ".join(missing))
            record_service_error(
                f"task graph: {service} dependent_prev_task entr(y/ies) "
                f"match no orchestrated service — ignored: "
                f"{' '.join(missing)}",
                dedupe_key=f"task-graph:unresolved:{service}",
                detail={"service": service, "unresolved": list(missing)},
                service=_CAUTION_SERVICE, severity="warning")
        self._break_cycles()

    def _break_cycles(self) -> None:
        """Depth-first over the graph; a back-edge (a task that depends
        on its own ancestor) is dropped — the two tasks then start in
        the canonical order instead of waiting on each other forever."""
        WHITE, GRAY, BLACK = 0, 1, 2
        color = dict.fromkeys(self.tasks, WHITE)
        for root in self.tasks:
            if color[root] != WHITE:
                continue
            color[root] = GRAY
            stack = [(root, iter(sorted(self.deps[root])))]
            while stack:
                node, children = stack[-1]
                for child in children:
                    if color[child] == GRAY:
                        self.deps[node] = frozenset(
                            d for d in self.deps[node] if d != child)
                        self.cycles.append((node, child))
                    elif color[child] == WHITE:
                        color[child] = GRAY
                        stack.append((child, iter(sorted(self.deps[child]))))
                        break
                else:
                    color[node] = BLACK
                    stack.pop()
        for node, child in self.cycles:
            logger.warning("task graph: dependency cycle %s -> %s — the "
                           "back-edge is ignored", node, child)
        if self.cycles:
            record_service_error(
                "task graph: dependent_prev_task cycle(s) — back-edge(s) "
                "ignored: " + "; ".join(f"{a} -> {b}"
                                        for a, b in self.cycles),
                dedupe_key="task-graph:cycle",
                detail={"edges": [list(e) for e in self.cycles]},
                service=_CAUTION_SERVICE, severity="warning")

    # ------------------------------------------------------------------
    # reads
    # ------------------------------------------------------------------

    def task(self, service: str) -> TaskSpec | None:
        return self.tasks.get(service)

    def dependents(self, service: str) -> frozenset[str]:
        """The tasks that wait on ``service``."""
        return frozenset(s for s, deps in self.deps.items()
                         if service in deps)

    def services_of_tier(self, tier: str) -> list[str]:
        """The universe's tasks held by ``tier``, in step order."""
        return sorted((s for s, t in self.tasks.items() if t.tier == tier),
                      key=lambda s: min(int(step.num)
                                        for step in self.tasks[s].steps))

    def band(self, service: str) -> int:
        """The task's start band. The DAILY DOWNLOADS go first; then
        every other daily task — and every task of one of the pass's
        OWN tiers whatever its freq (monitoring_occasionally rides the
        daily chain as an ``occasionally`` step: dropping it as
        non-daily would silently take the nightly replica-lag /
        schema-drift check off the pass). A non-daily task OUTSIDE the
        pass's tiers (pulled in by nothing, or a non-daily dependency)
        sits in the never-started band."""
        task = self.tasks[service]
        if task.is_daily_download:
            return BAND_DAILY_DOWNLOAD
        if task.is_daily or task.tier in self.pass_tiers:
            return BAND_DAILY
        return BAND_NEVER_STARTED

    def startable(self, service: str) -> bool:
        """Whether the daily driver may start the task at all."""
        return self.band(service) != BAND_NEVER_STARTED

    def order_key(self, service: str) -> tuple[int, int, int, int]:
        """(band, -priority, tier rank, first step number) — the start
        order of the ready tasks."""
        task = self.tasks[service]
        return (self.band(service), -task.priority,
                self._tier_rank.get(task.tier, len(self._tier_rank)),
                min(int(step.num) for step in task.steps))

    def sorted_services(self) -> list[str]:
        """The universe in start order."""
        return sorted(self.tasks, key=self.order_key)

    def extend(self, tiers: list[str]) -> "TaskGraph":
        """A fresh graph over this one's tiers plus ``tiers`` (the stage
        data phase pulls in the tier that owns a gap)."""
        return TaskGraph.load(self.pass_tiers + [
            t for t in tiers if t not in self.pass_tiers],
            self._chain_order)

    def plan_rows(self) -> list[dict]:
        """The graph as plain rows (the task-plan API face and the
        studies): one per task, in start order."""
        rows: list[dict] = []
        for service in self.sorted_services():
            task = self.tasks[service]
            rows.append({
                "service": service, "tier": task.tier,
                "steps": list(task.step_nums), "band": self.band(service),
                "priority": task.priority, "freq": task.freq,
                "resident": task.is_resident,
                "start_time": task.start_time,
                "dependent_prev_task": list(task.dep_entries),
                "waits_on": sorted(self.deps[service]),
                "unresolved": list(self.unresolved.get(service, ())),
            })
        return rows
