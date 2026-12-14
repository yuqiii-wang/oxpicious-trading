"""The VRAM governance of the GPU lane — how much of the card the PDF→Markdown
runtime child may hold, when it may hold it, and when it gives it up
(user-directed 2026-12-14: "ensure vram pre check, allocation, and vram
release to prevent mem outage and racing for mem ownership against the
main llm and GPU processes").

The card is SHARED and this lane is its least important tenant. The
local-model host cold-loads its Jev / OCR models on first use with no
memory check of its own; the nightly pipelines take nearly all of the
32.6 GiB card (free VRAM swung 29 → 0.6 GiB within minutes,
2026-12-14); every pipeline needs 8 GiB free to start
(``_common.pre_check.MIN_GPU_FREE_GB``). A runtime child holds 1.5–2.5
GiB for as long as it converts — unbudgeted, it is exactly the tenant
that tips those others over.

THE RULE — the lane lives on SPARE memory only::

    free − the house reserve − the child's fixed overhead
        = what the lane may take (× the usage cap, never over the lane cap,
          split evenly over the layout engine's sessions)

PRE-CHECK    the child probes the card before it builds a CUDA session.
             Not enough → it converts its directory on the capped CPU
             lane instead and says so in one log line. Not a caution: a
             busy card is the card's normal state, not a fault. The check
             is the CHILD's own (:class:`GpuLane`), so every converter
             that starts a child is governed — a crawler started before
             this module existed included.
ALLOCATION   admitted → each layout session's ONNX arena is capped at
             the budget (``gpu_mem_limit``, :mod:`.onnx_policy`): the
             lane can never grow past what it was admitted for, whatever
             the reports bring. The cap costs nothing: the widest reports
             convert under 512 MiB per session with a byte-identical
             output (2026-12-14 measurement), and a capped child settles
             at about 1.5 GiB against 2.45 GiB uncapped.
OWNERSHIP    one GPU child on the card at a time (:class:`LaneLease`, a
             lock across processes): two crawlers never count the same
             free memory twice. A child that finds the lease taken
             converts on the CPU lane — it never waits.
RELEASE      one child per directory, and its exit hands everything back
             (the arena never shrinks inside a process; measured 2026-12-14
             an uncapped child settles at its high-water mark — 2.19 →
             2.45 GiB over the first five reports and no further — and
             the card is back to its baseline the moment it exits). Under
             pressure it exits EARLY: :class:`RuntimeVramWatch` reads the
             card while the child converts — free memory under the
             reserve for a few samples → it stops at the next report
             boundary (the .md already written stay); under the emergency
             floor → it exits at once. Exit code :data:`EXIT_YIELD` tells
             the parent (:mod:`.gpu_runtime`), which gives the card a
             moment, hands the rest to a fresh child (that child decides
             again), and finishes in its own capped CPU lane if the card
             stays busy.

The card is read device-wide, and only that way: WSL's nvidia-smi
reports no per-process GPU memory and does not even list every process
on the card (2026-12-14), so a child cannot measure its own holding —
it reasons about what is FREE. The other tenants read the card the same
way (nvidia-smi / torch), so to them the lane's memory is simply "used":
the reserve is what keeps their start gate and the model host's cold
loads working, and nothing here needs them to know the lane exists.

Parameters live on :class:`LaneVramBudget`, each with an environment
override for operators and tests (values in GiB): the reserve
``PDF_TO_MD_GPU_RESERVE_GB``, the per-session lane cap
``PDF_TO_MD_GPU_LANE_CAP_GB``, the smallest admitted per-session budget
``PDF_TO_MD_GPU_LANE_MIN_GB``, the child's fixed overhead
``PDF_TO_MD_GPU_OVERHEAD_GB`` and the emergency floor
``PDF_TO_MD_GPU_EMERGENCY_GB``. ``PDF_TO_MD_GPU_FREE_FILE`` points the
probe at a file holding a free-memory reading in MiB — the test double
that drives admission and pressure without touching the card.
"""
from __future__ import annotations

import logging
import os
import tempfile
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from _common.pre_check import MIN_GPU_FREE_GB, _query_best_gpu_free_bytes

logger = logging.getLogger(__name__)

GIB = 1024 ** 3
MIB = 1024 ** 2

#: The child's exit code for "I gave the card up" — the rest of the
#: directory is still to do.
EXIT_YIELD = 4

# ---------------------------------------------------------------- defaults
#: How many session arenas ONE runtime child fills — the budget is each
#: arena's limit and the admission reserves for all of them. ONNX Runtime
#: gives every session its own CUDA arena (measured 2026-12-14: a child
#: converts the widest reports under a 512 MiB limit PER SESSION with a
#: byte-identical output, which a single shared 512 MiB arena could not)
#: and the layout engine builds three (detection, image features, table
#: grid).
LANE_ARENAS = 3

#: The most ONE session's arena may hold — twice what the widest reports
#: need (2026-12-14 measurement), so the cap is never what a report runs
#: into; a child then holds at most 3 GiB of arenas.
LANE_VRAM_CAP_BYTES = 1 * GIB

#: Below this budget per session the lane stays off the card: the widest
#: reports measured need just under 512 MiB in a session, and a child
#: that fails on its own arena buys nothing.
LANE_VRAM_MIN_BYTES = 640 * MIB

#: What the child holds OUTSIDE the arenas — the CUDA context and the
#: cuDNN / cuBLAS libraries it loads. The whole child settles at 2.45 GiB
#: with arenas of at most 1.5 GiB (2026-12-14 measurement); this rounds
#: the remainder up.
LANE_OVERHEAD_BYTES = 1 * GIB

#: Device-wide free memory under this means the card is exhausted for
#: EVERYONE: the child leaves at once, mid-report.
LANE_EMERGENCY_BYTES = 1 * GIB

#: The share of the spare memory the lane may claim — the house cap
#: (``_common.df_utils._thresholds.VRAM_USAGE_CAP``, not imported here:
#: that package activates cudf.pandas on import and must not load in the
#: runtime child). Headroom for the estimate being wrong.
LANE_USAGE_CAP = 0.75

#: What the runtime's self-check needs to build one CUDA session.
SELF_CHECK_BYTES = 1 * GIB

#: How often the running child reads the card, and for how many samples
#: free memory must sit under the reserve before the lane yields.
LANE_WATCH_S = 2.0
LANE_PRESSURE_SAMPLES = 3

RESERVE_ENV = "PDF_TO_MD_GPU_RESERVE_GB"
CAP_ENV = "PDF_TO_MD_GPU_LANE_CAP_GB"
MIN_ENV = "PDF_TO_MD_GPU_LANE_MIN_GB"
OVERHEAD_ENV = "PDF_TO_MD_GPU_OVERHEAD_GB"
EMERGENCY_ENV = "PDF_TO_MD_GPU_EMERGENCY_GB"

#: The test double's switch: a file holding a free-memory reading in MiB.
FREE_FILE_ENV = "PDF_TO_MD_GPU_FREE_FILE"

LANE_LOCK_NAME = "pdf2md-gpu-lane.lock"


def _env_gib(name: str, default: int) -> int:
    """``name`` holds a number of GiB (a missing or unparsable value
    leaves the default)."""
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        return max(0, int(float(raw) * GIB))
    except ValueError:
        return default


def gib(value: Optional[int]) -> str:
    """A byte count for a log line ('?' when unknown; MiB under 1 GiB)."""
    if value is None:
        return "?"
    return f"{value / MIB:.0f} MiB" if value < GIB else f"{value / GIB:.1f} GiB"


# ------------------------------------------------------------------ probe
class LaneVramProbe(ABC):
    """Reads the card's FREE memory — device-wide, every process'
    allocations already deducted (WSL reports no per-process GPU memory,
    so the device is the only honest reading)."""

    @abstractmethod
    def free_bytes(self) -> Optional[int]:
        """One reading; ``None`` when the card cannot be read."""


class NvidiaSmiProbe(LaneVramProbe):
    """The house probe (`_common.pre_check`'s nvidia-smi read: the GPU
    with the most free memory) — reused, not re-rolled. About 60 ms a
    reading."""

    def free_bytes(self) -> Optional[int]:
        free, _name = _query_best_gpu_free_bytes()
        return None if free is None else int(free)


class FileProbe(LaneVramProbe):
    """The test double: a file holding a reading in MiB."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def free_bytes(self) -> Optional[int]:
        try:
            return int(self.path.read_text(encoding="utf-8").strip()) * MIB
        except (OSError, ValueError):
            return None


def lane_vram_probe() -> LaneVramProbe:
    """The probe this process reads the card with: the file double when
    ``PDF_TO_MD_GPU_FREE_FILE`` is set, else nvidia-smi."""
    path = os.environ.get(FREE_FILE_ENV)
    return FileProbe(Path(path)) if path else NvidiaSmiProbe()


# ----------------------------------------------------------------- budget
class LaneVramPlan(BaseModel):
    """One admission's arithmetic."""

    free_bytes: Optional[int] = None
    spare_bytes: int = 0
    admitted: bool = False
    budget_bytes: int = 0
    reason: str = ""

    def summary(self) -> str:
        if self.admitted:
            return (f"{gib(self.free_bytes)} free, {gib(self.spare_bytes)} spare "
                    f"→ {gib(self.budget_bytes)} per session arena "
                    f"(× {LANE_ARENAS})")
        return f"{self.reason} ({gib(self.free_bytes)} free)"


class LaneVramBudget(BaseModel):
    """The rule's numbers (the module docstring); see the ``*_ENV`` names
    for the overrides."""

    reserve_bytes: int = Field(default_factory=lambda: _env_gib(
        RESERVE_ENV, int(MIN_GPU_FREE_GB * GIB)))
    overhead_bytes: int = Field(default_factory=lambda: _env_gib(
        OVERHEAD_ENV, LANE_OVERHEAD_BYTES))
    cap_bytes: int = Field(default_factory=lambda: _env_gib(
        CAP_ENV, LANE_VRAM_CAP_BYTES))
    min_bytes: int = Field(default_factory=lambda: _env_gib(
        MIN_ENV, LANE_VRAM_MIN_BYTES))
    emergency_bytes: int = Field(default_factory=lambda: _env_gib(
        EMERGENCY_ENV, LANE_EMERGENCY_BYTES))
    usage_cap: float = Field(default=LANE_USAGE_CAP, gt=0.0, le=1.0)

    def plan(self, free: Optional[int]) -> LaneVramPlan:
        """May a child hold the card given ``free`` bytes — and how much
        of it (its arena budget)?"""
        if free is None:
            return LaneVramPlan(reason="the card cannot be read")
        spare = max(0, free - self.reserve_bytes - self.overhead_bytes)
        budget = min(self.cap_bytes,
                     int(self.usage_cap * spare) // LANE_ARENAS)
        if budget >= self.min_bytes:
            return LaneVramPlan(free_bytes=free, spare_bytes=spare,
                                admitted=True, budget_bytes=budget)
        return LaneVramPlan(
            free_bytes=free, spare_bytes=spare,
            reason=f"only {gib(spare)} spare beyond the {gib(self.reserve_bytes)} "
                   f"reserve and {gib(self.overhead_bytes)} overhead; "
                   f"{LANE_ARENAS} session arena(s) need "
                   f"{gib(self.min_bytes)} each")

    def self_check_allowed(self, free: Optional[int]) -> bool:
        """Is there spare memory to build one CUDA session for the
        runtime's self-check? (Without it the check stops short of the
        session — a starved card must never read as a broken runtime.)"""
        return free is not None and (
            free - self.reserve_bytes - self.overhead_bytes >= SELF_CHECK_BYTES)


# ------------------------------------------------------------------ lease
class LaneLease:
    """One GPU child on the card at a time: a lock file in the system
    temp directory carrying the holder's pid. A holder that is gone (the
    child was killed) leaves its file — the next child sees the dead pid
    and takes the lease over."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path is not None else (
            Path(tempfile.gettempdir()) / LANE_LOCK_NAME)
        self.held = False

    def acquire(self) -> bool:
        """Take the lease for this process; False when another live
        child holds it or the file cannot be written."""
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(fd, f"{os.getpid()}\n".encode("ascii"))
                os.close(fd)
                self.held = True
                return True
            except FileExistsError:
                if self._holder_alive():
                    return False
                self.path.unlink(missing_ok=True)   # a child that is gone
            except OSError:
                return False
        return False

    def release(self) -> None:
        if self.held:
            self.held = False
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass

    def holder_pid(self) -> Optional[int]:
        try:
            return int(self.path.read_text(encoding="ascii").strip())
        except (OSError, ValueError):
            return None

    def _holder_alive(self) -> bool:
        pid = self.holder_pid()
        if pid is None or pid == os.getpid():
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except OSError:
            return True          # alive, another user's
        return True


# ------------------------------------------------------------------ yield
class LaneYield(Exception):
    """The lane gives the card up: raised between two reports of a
    directory by the converter when the watch asks for it. The reports
    already converted stay converted."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


_WATCH: Optional["RuntimeVramWatch"] = None


def yield_requested() -> Optional[str]:
    """Why the running child must stop at the next report boundary
    (None: it must not) — read by the converter's directory loop."""
    watch = _WATCH
    return None if watch is None else watch.reason


class RuntimeVramWatch(threading.Thread):
    """Runs in the runtime's child while it holds the card. Free memory
    under the reserve for :data:`LANE_PRESSURE_SAMPLES` readings → the
    child stops at the next report; under the emergency floor → it
    leaves the card at once (another tenant is allocating into an
    exhausted card — every second counts, the report in hand is redone
    elsewhere)."""

    def __init__(self, budget: LaneVramBudget, probe: LaneVramProbe,
                 *, check_s: float = LANE_WATCH_S,
                 pressure_samples: int = LANE_PRESSURE_SAMPLES) -> None:
        super().__init__(daemon=True, name="pdf2md-vram-watch")
        self.budget = budget
        self.probe = probe
        self.check_s = check_s
        self.pressure_samples = pressure_samples
        self.reason: Optional[str] = None

    def run(self) -> None:
        under = 0
        while True:
            time.sleep(self.check_s)
            free = self.probe.free_bytes()
            if free is None:
                under = 0
                continue
            if free < self.budget.emergency_bytes:
                logger.warning("[pdf2md] GPU lane: %s free — under the %s "
                               "emergency floor; leaving the card NOW",
                               gib(free), gib(self.budget.emergency_bytes))
                logging.shutdown()
                os._exit(EXIT_YIELD)
            under = under + 1 if free < self.budget.reserve_bytes else 0
            if under >= self.pressure_samples and self.reason is None:
                self.reason = (f"{gib(free)} free, under the "
                               f"{gib(self.budget.reserve_bytes)} reserve for "
                               f"{under} readings")
                logger.warning("[pdf2md] GPU lane: %s — stopping at the end "
                               "of the current report", self.reason)


# ------------------------------------------------------------------- lane
class GpuLane:
    """The runtime child's side of the rule: one admission per child
    (:meth:`admit` — the pre-check and the lease), the watch while it
    holds the card, and the release."""

    def __init__(self, budget: Optional[LaneVramBudget] = None,
                 probe: Optional[LaneVramProbe] = None,
                 lease: Optional[LaneLease] = None) -> None:
        self.budget = budget if budget is not None else LaneVramBudget()
        self.probe = probe if probe is not None else lane_vram_probe()
        self.lease = lease if lease is not None else LaneLease()
        self.plan: Optional[LaneVramPlan] = None
        self._watch: Optional[RuntimeVramWatch] = None

    @property
    def admitted(self) -> bool:
        return self.plan is not None and self.plan.admitted

    @property
    def device(self) -> str:
        """Where this child's layout models run: ``cuda`` only when it
        was admitted."""
        return "cuda" if self.admitted else "cpu"

    @property
    def arena_bytes(self) -> int:
        """The budget the layout sessions' arenas are capped at."""
        return self.plan.budget_bytes if self.plan is not None and self.plan.admitted \
            else self.budget.cap_bytes

    def admit(self) -> LaneVramPlan:
        """Probe the card, size the budget, take the lease — and log the
        one line every reader of the log looks for."""
        global _WATCH
        plan = self.budget.plan(self.probe.free_bytes())
        if plan.admitted and not self.lease.acquire():
            plan = plan.model_copy(update={
                "admitted": False, "budget_bytes": 0,
                "reason": f"another runtime child holds the lane (pid "
                          f"{self.lease.holder_pid()})"})
        self.plan = plan
        if plan.admitted:
            logger.info("[pdf2md] GPU lane ADMITTED: %s (cap %s, reserve %s "
                        "kept free)", plan.summary(), gib(self.budget.cap_bytes),
                        gib(self.budget.reserve_bytes))
            self._watch = RuntimeVramWatch(self.budget, self.probe)
            self._watch.start()
            _WATCH = self._watch
        else:
            logger.info("[pdf2md] GPU lane not admitted — %s; this directory "
                        "converts on the CPU, capped", plan.summary())
        return plan

    def release(self) -> None:
        """The card back: the watch stops asking and the lease is given
        up. The child's exit releases the memory itself."""
        global _WATCH
        _WATCH = None
        self.lease.release()
