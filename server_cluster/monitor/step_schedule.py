"""server_cluster.monitor.step_schedule — the per-source schedule of one
tier run.

The 2026-11-28 replacement of the consecutive-wave runner: a step
STARTS as soon as its own source is free instead of waiting for the
step before it (the former waves drained fully before the next opened,
so one slow step idled every other host — 2026-11-28: a 2h40 news crawl
held nine steps on nine idle hosts). Three things decide when a waiting
step may start (:meth:`StepSchedule.admissible`):

- ``src_host`` — no two in-flight steps of the run share a host group
  (their anti-bot pacing stays serial), and a step WITHOUT ``src_host``
  takes the SERIAL slot: it runs alone and nothing runs beside it (the
  escape hatch for must-stay-serial steps — ``downloads_once``'s bulk
  DB writes, every non-download tier, whose steps carry no host and so
  run one at a time in step order exactly as before).
- ``after`` — the explicit ordering: the scripts (steps of the SAME
  tier file) that must EXIT before this step starts, whatever their
  exit code (a failed dependency never strands its dependents — the
  tier counts failures, it does not stop for them). A dependency the
  arrangement skipped (never spawned in this pass) counts as exited.
- ``not_before`` — a publish gate, ``HH:MM`` Asia/Shanghai: some
  sources publish after the evening begins (the SSE options EOD
  snapshot ~16:29, the CSIndex sweep's ``EOD_EXPECT_HOUR`` 17), so the
  step holds until the clock passes. The gate is honored only while it
  is within :data:`NOT_BEFORE_REACH_S` ahead of now: a fire before the
  gate waits it out (the 16:00-era fire sat 30-60 minutes from the
  gates; the 21:00 fire starts past them all), but a run more than the
  reach from the gate — the 07:15 back-fill, 9h+ away — is not the pass
  the gate was written for and starts at once (a manual run inside the
  3h before a gate waits it out like a fire would).

File position (the step number) delays nothing: it only breaks ties
among the steps admissible at the same moment. The concurrent-children
cap (the runner's width cap, the former wave width) bounds the run.
"""
from __future__ import annotations

import logging
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import HTTPException

from .data_definitions import OrchestrationStep

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

# How far AHEAD of now a ``not_before`` gate is still honored (seconds).
# A nightly fire before its gates waits them out (the 16:00-era fire sat
# 30-60 minutes from the gates; the 21:00 fire is past them all); the
# 07:15 back-fill faces the same gates 9+ hours away and must not park
# the whole morning pass on them. Env-overridable.
NOT_BEFORE_REACH_ENV = "ORCHESTRATION_NOT_BEFORE_REACH_S"
_DEFAULT_NOT_BEFORE_REACH_S = 3 * 3600.0

_CLOCK_RE = re.compile(r"([01]\d|2[0-3]):([0-5]\d)")

# The slot a step WITHOUT ``src_host`` holds while it runs.
SERIAL_SLOT = ""


def not_before_reach_s() -> float:
    raw = os.environ.get(NOT_BEFORE_REACH_ENV)
    if raw is None:
        return _DEFAULT_NOT_BEFORE_REACH_S
    try:
        reach = float(raw)
    except ValueError:
        logger.warning("%s=%r unreadable — using %.0f",
                       NOT_BEFORE_REACH_ENV, raw,
                       _DEFAULT_NOT_BEFORE_REACH_S)
        return _DEFAULT_NOT_BEFORE_REACH_S
    return max(0.0, reach)


def parse_after(raw: object, file: str, num: str,
                known: frozenset[str]) -> tuple[str, ...]:
    """The step's ``after`` list validated against the tier's own
    scripts: a step can only be ordered after a step of the SAME tier
    file (a single-tier run cannot wait on another tier's) — 422 for a
    malformed list or a name outside the file."""
    if raw is None:
        return ()
    if (not isinstance(raw, list)
            or not all(isinstance(s, str) and s for s in raw)):
        raise HTTPException(
            status_code=422,
            detail=f"orchestration file {file} step {num}: after must "
                   "be a list of this tier's step scripts")
    outside = [s for s in raw if s not in known]
    if outside:
        raise HTTPException(
            status_code=422,
            detail=f"orchestration file {file} step {num}: after names "
                   f"step(s) outside this tier file: {outside}")
    return tuple(raw)


def parse_not_before(raw: object, file: str, num: str) -> str | None:
    """The step's ``not_before`` gate as written (``HH:MM``), or None."""
    if raw is None:
        return None
    if not isinstance(raw, str) or _CLOCK_RE.fullmatch(raw) is None:
        raise HTTPException(
            status_code=422,
            detail=f"orchestration file {file} step {num}: not_before "
                   f"must be 'HH:MM' Asia/Shanghai, got {raw!r}")
    return raw


class StepSchedule:
    """The per-source schedule of one tier run: which steps still wait,
    which may start now, and which slots the active ones hold.

    A step moves waiting -> active (:meth:`admissible` takes it out
    with its slot reserved — the runner then submits it, or the
    priority board holds it back with the slot STILL reserved, so a
    same-host later step cannot overtake it) -> exited
    (:meth:`finish`, any outcome) or parked in the resource-retry queue
    (:meth:`release`; it returns through :meth:`requeue`). Pure
    bookkeeping — no I/O and no clock of its own: the runner passes
    ``now`` in."""

    def __init__(self, steps: list[OrchestrationStep],
                 skipped: tuple[str, ...] = (),
                 width_cap: int = 8) -> None:
        self.width_cap = width_cap
        self._waiting: list[OrchestrationStep] = sorted(
            steps, key=lambda s: int(s.num))
        # The scripts that already left the run — what ``after`` waits
        # on: the arrangement's skipped steps at once, then every
        # exited step.
        self._exited: set[str] = set(skipped)
        # step num -> the step holding a slot (submitted, or held back
        # by the priority board).
        self._active: dict[str, OrchestrationStep] = {}

    @property
    def waiting(self) -> bool:
        return bool(self._waiting)

    def still_waiting(self) -> list[OrchestrationStep]:
        """The steps not yet admitted, in step order (the runner's
        end-of-run guard: a step still here never became admissible)."""
        return list(self._waiting)

    def waiting_on(self, scripts: set[str]) -> bool:
        """Whether any waiting step depends through ``after`` on one of
        ``scripts`` — the steps parked in the resource-retry queue. A
        dependency that is merely WAITING (held for its own
        ``not_before`` gate) does not count: it is still admitted by
        this same schedule once its gate passes."""
        return any(any(dep in scripts for dep in step.after)
                   for step in self._waiting)

    def active(self, num: str) -> OrchestrationStep:
        """The active step number ``num`` (the runner's handle on a
        step held back by the priority board)."""
        return self._active[num]

    @staticmethod
    def slot_of(step: OrchestrationStep) -> str:
        return step.src_host or SERIAL_SLOT

    def _slots(self) -> set[str]:
        return {self.slot_of(s) for s in self._active.values()}

    def _after_met(self, step: OrchestrationStep) -> bool:
        return all(dep in self._exited for dep in step.after)

    def gate(self, step: OrchestrationStep, now: datetime) -> datetime | None:
        """The step's honored ``not_before`` gate as a datetime — None
        when it carries none, the clock has passed it, or it lies
        further ahead than the reach (a run that far from the gate is
        not the pass the gate was written for)."""
        if step.not_before is None:
            return None
        hh, mm = (int(part) for part in step.not_before.split(":"))
        at = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        wait_s = (at - now).total_seconds()
        if wait_s <= 0 or wait_s > not_before_reach_s():
            return None
        return at

    def gate_wait(self, now: datetime) -> float:
        """Seconds until the earliest honored gate among the WAITING
        steps (0 = none)."""
        soonest = 0.0
        for step in self._waiting:
            at = self.gate(step, now)
            if at is None:
                continue
            wait_s = (at - now).total_seconds()
            if soonest == 0.0 or wait_s < soonest:
                soonest = wait_s
        return soonest

    def admissible(self, now: datetime) -> list[OrchestrationStep]:
        """Take out of the waiting list, in step order, every step that
        may start NOW and return them — each holds its slot from here
        until :meth:`finish` / :meth:`release`. A step is admissible
        when its ``after`` dependencies have exited, its gate has
        passed, its slot is free (nothing in flight on its host; a
        serial step only over an EMPTY schedule, and nothing beside a
        serial step) and the run is under the width cap."""
        slots = self._slots()
        taken: list[OrchestrationStep] = []
        still: list[OrchestrationStep] = []
        for step in self._waiting:
            slot = self.slot_of(step)
            slot_free = ((not slots) if slot == SERIAL_SLOT
                         else (slot not in slots
                               and SERIAL_SLOT not in slots))
            if (len(slots) < self.width_cap and slot_free
                    and self._after_met(step)
                    and self.gate(step, now) is None):
                slots.add(slot)
                self._active[step.num] = step
                taken.append(step)
            else:
                still.append(step)
        self._waiting = still
        return taken

    def finish(self, step: OrchestrationStep) -> None:
        """The step left the run for good, whatever its outcome: its
        slot frees and the steps waiting on it through ``after`` may
        start."""
        self._active.pop(step.num, None)
        self._exited.add(step.script)

    def release(self, step: OrchestrationStep) -> None:
        """The step's child exited a resource code and the step sits in
        the retry queue: its slot frees now, but it has NOT exited (its
        dependents keep waiting) and it comes back through
        :meth:`requeue`."""
        self._active.pop(step.num, None)

    def requeue(self, steps: list[OrchestrationStep]) -> None:
        """Return retried steps to the waiting list in step order (a
        slot is claimed again only when the step is admitted)."""
        for step in steps:
            self._active.pop(step.num, None)
        self._waiting = sorted([*self._waiting, *steps],
                               key=lambda s: int(s.num))
