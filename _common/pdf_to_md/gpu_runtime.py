"""The GPU runtime of the PDF→Markdown conversion — a second Python
environment beside this one, carrying the ``onnxruntime-gpu`` wheel, in
which a conversion runs as a child process.

Why a second environment: the GPU build of ONNX Runtime cannot coexist
with the CPU wheel in one environment (both install the same
``onnxruntime`` module), and the live conda base every resident server
restarts onto keeps its CPU wheel. The runtime is a plain venv made
WITH this environment's site-packages (``--system-site-packages`` +
``onnxruntime-gpu`` installed without dependencies), so it sees every
package this environment has and shadows only onnxruntime. The CUDA 13 /
cuDNN 9 libraries it loads are the ones torch's CUDA build already ships
under ``<site-packages>/nvidia/*/lib`` — :meth:`GpuRuntime.child_env`
puts them on the child's loader path.

Three things guard it (user-directed 2026-12-13: "add init and pre-check
of the GPU environment ... send warning to cautions, prepare a script
auto set up on missing py env"):

PRE-CHECK — :meth:`GpuRuntime.precheck` does not trust the interpreter
to exist: it runs the runtime's self-check in the runtime's own
interpreter (:data:`SELF_CHECK_CODE` — onnxruntime imports, has the CUDA
provider, and a CUDA session of one of the layout models can be BUILT
with the libraries on the loader path, which is where a broken runtime
actually fails). The CUDA session is skipped when the card has no spare
memory for it — a starved card must never read as a broken runtime.
Cached per process; a healthy result stands, an unhealthy one is retried
after ``PRECHECK_RETRY_S``.

CAUTIONS — a runtime that is missing or broken on a host that HAS an
NVIDIA GPU is a row in ``monitor.caution_log`` (the Monitor → Cautions
tab, source=service): a WARNING while the conversion goes on, on the
capped CPU lane; an ERROR when the runtime's child fails mid-run. A
host with no NVIDIA GPU gets a log line only — there the CPU is the
expected lane.

SET-UP — ``scripts/pdf_gpu_runtime_setup.sh`` (the command line in
``gpu_runtime_cli.py``) (re)builds the runtime: :class:`GpuRuntimeInstaller`
creates the venv, installs the pinned wheel and re-runs the pre-check;
one set-up at a time per host (:class:`SetupLock`). It runs from three
places: by hand; from ``scripts/wsl_boot_services.sh`` at every WSL boot
(in the background — the fleet start never waits for it); and from a
converter that finds the runtime missing (:meth:`GpuRuntime.start_setup`,
in the background too — that process converts on the capped CPU
meanwhile and its next directory hand-off picks the GPU up once the
runtime is ready). A set-up that fails is an ERROR caution of its own,
and a converter that still finds the runtime missing an hour later
starts the set-up again.

The hand-off itself: the converter's ``convert`` / ``convert_dir`` start
``<runtime python> -u -m _common.pdf_to_md <path> --config-stdin`` with
the converter's configuration as JSON on stdin and
``layout_device=cuda``; the child converts exactly as this process would
— same modes, same beside-the-PDF .md — with the layout models on the
CUDA provider and every thread pool capped
(:class:`onnx_policy.LayoutRuntimePolicy`). It never hands off again
(``PDF_TO_MD_IN_GPU_RUNTIME`` marks the child) and it stops when the
process that started it is gone (:class:`RuntimeParentWatch`). A child
that fails is logged, recorded as a caution, and the conversion falls
back to this process's capped CPU lane, file by file (the .md the child
already wrote are fresh and stay).

THE CARD — the child is the tenant that allocates, so the child is also
the one that decides whether it may (:mod:`.vram_lane`, user-directed
2026-12-14): it probes the free memory, is admitted only onto what is
spare beyond the house reserve, holds it inside a budgeted arena and
gives it up under pressure. A child that finds no room still completes
the directory — on the capped CPU inside the runtime — so this hand-off
succeeds either way; only a child that gave the card up mid-way (exit
:data:`.vram_lane.EXIT_YIELD`) comes back here, to be replaced by a
fresh one after ``YIELD_RETRY_S`` or, if the card stays busy, by this
process's CPU lane.

Measured 2026-12-13 on the 24-core / RTX 5090 host, one ONNX thread:
the layout step of a 207-page report costs 25 CPU-seconds on the CUDA
provider against 55 on the CPU (about 1,500 uncapped); the child peaks
at 8 threads against the uncapped lane's 97.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import venv
from pathlib import Path
from typing import Any, ClassVar, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

from .models import PdfToMdConfig
from .onnx_policy import (BLAS_THREAD_ENV, LayoutDevice)
from .vram_lane import EXIT_YIELD, LaneVramBudget, SELF_CHECK_BYTES, lane_vram_probe

logger = logging.getLogger(__name__)

#: What the pre-check can find: ``ok`` (a CUDA session of a layout model
#: was built in the runtime), ``missing`` (no interpreter at the
#: configured location) or ``broken`` (one exists; the self-check
#: failed).
GpuRuntimeState = Literal["ok", "missing", "broken"]

#: Names the GPU runtime's interpreter (an absolute path) — the override
#: of the default location below.
GPU_PYTHON_ENV = "PDF_TO_MD_GPU_PYTHON"

#: Set in the runtime's child process: this process IS the runtime — it
#: converts in place and never hands off again.
IN_RUNTIME_ENV = "PDF_TO_MD_IN_GPU_RUNTIME"

#: The interpreter used when the variable is unset: the ``bin/python`` of
#: a venv of this name in the user's home directory. Missing = no GPU
#: runtime until the set-up (re)builds it — the layout models run on the
#: CPU, capped.
DEFAULT_GPU_PYTHON = "~/pdfgpu-venv/bin/python"

#: The ``onnxruntime-gpu`` release the set-up installs: 1.27 is the first
#: line built with CUDA 13, the libraries torch's cu130 build ships under
#: ``nvidia/cu13`` in this environment (a CUDA 12 torch needs the cu12
#: wheel line instead). Override: ``PDF_TO_MD_ONNXRUNTIME_GPU``.
ONNXRUNTIME_GPU_VERSION = "1.27.0"

#: Overrides the pinned wheel release.
ONNXRUNTIME_GPU_ENV = "PDF_TO_MD_ONNXRUNTIME_GPU"

#: The operator entry of the set-up (the CLI below is its engine).
SETUP_SCRIPT = "scripts/pdf_gpu_runtime_setup.sh"

#: Where the set-up writes when nothing else captures its output.
SETUP_LOG = "logs/pdf_gpu_runtime_setup.log"

#: An unhealthy pre-check is retried after this long (a healthy one
#: stands for the process) — how soon a running crawler notices a
#: runtime that the background set-up has just finished.
PRECHECK_RETRY_S = 300.0

#: A set-up lock older than this belongs to a set-up that died.
SETUP_LOCK_STALE_S = 2 * 3600.0

#: A converter that still finds the runtime missing this long after it
#: started the set-up starts it again (the first may have failed on a
#: dropped download).
SETUP_RESTART_S = 3600.0

#: The service a set-up's own caution is filed under (the set-up is no
#: registered service; this names it and keeps every set-up failure on
#: the one row).
SETUP_SERVICE = "_common.pdf_to_md"

#: The repository root — the child's working directory, so its
#: ``-m _common.pdf_to_md`` resolves this package.
REPO_ROOT = Path(__file__).resolve().parents[2]

_CAUTION_MISSING = "pdf2md:gpu_runtime:unavailable"
_CAUTION_FAILED = "pdf2md:gpu_runtime:child_failed"
_CAUTION_SETUP = "pdf2md:gpu_runtime:setup_failed"

#: After a child gave the card up (:data:`.vram_lane.EXIT_YIELD`), how
#: long the other tenant keeps the memory before a fresh child asks, and
#: how many times per directory — then the rest converts on the CPU.
YIELD_RETRY_S = 20.0
MAX_YIELDS = 3

#: The runtime's self-check, run by :class:`GpuRuntimeProbe` in the
#: runtime's own interpreter, in two tiers. Tier 1 needs no memory for
#: the card: onnxruntime imports and has the CUDA provider. Tier 2 builds
#: a CUDA session of a layout model — the part a broken runtime fails on
#: (a wheel that cannot find its CUDA / cuDNN libraries) — and is skipped
#: when the parent found no spare memory for it (``PDF2MD_SELFCHECK_CUDA
#: = 0``): a starved card must never read as a broken runtime (that
#: would caution and rebuild a healthy venv). It prints one marked JSON
#: line; ``session`` is True (built), None (skipped) or False (failed).
SELF_CHECK_CODE = '''
import json, os, sys
from pathlib import Path
result = {"onnxruntime": None, "cuda_provider": False, "session": False, "problem": None}
try:
    import onnxruntime as ort
    result["onnxruntime"] = ort.__version__
    result["cuda_provider"] = "CUDAExecutionProvider" in ort.get_available_providers()
    if not result["cuda_provider"]:
        result["problem"] = "this onnxruntime build has no CUDA provider"
    elif os.environ.get("PDF2MD_SELFCHECK_CUDA") == "0":
        result["session"] = None
    else:
        import pymupdf
        models = sorted((Path(pymupdf.__file__).parent / "layout").rglob("*.onnx"))
        session = ort.InferenceSession(
            str(models[0]),
            providers=[("CUDAExecutionProvider", {"gpu_mem_limit": %d}),
                       "CPUExecutionProvider"])
        result["session"] = session.get_providers()[0] == "CUDAExecutionProvider"
except Exception as exc:
    result["problem"] = (type(exc).__name__ + ": " + str(exc))[:300]
print("PDF2MD_SELF_CHECK " + json.dumps(result))
sys.exit(0 if result["session"] or result["session"] is None else 1)
''' % SELF_CHECK_BYTES

_SELF_CHECK_MARK = "PDF2MD_SELF_CHECK "


def _record_caution(severity: str, title: str, dedupe_key: str,
                    detail: Dict[str, Any],
                    service: Optional[str] = None) -> None:
    """One row in ``monitor.caution_log`` (the Monitor → Cautions tab),
    source=service, about the process that is running (or *service*).
    Never raises: a conversion must not depend on the caution writer. The
    recorder's queue is flushed here because a short-lived process (the
    standalone converter, the set-up) would otherwise exit before its
    daemon writer ran."""
    try:
        from _common.caution_log import flush, record_service_error

        record_service_error(title, dedupe_key=dedupe_key, detail=detail,
                             service=service, severity=severity)
        flush(3.0)
    except Exception as exc:  # noqa: BLE001 — a lost caution is logged, never raised
        logger.warning("[pdf2md] caution not recorded (%s): %s", title[:60], exc)


def _base_purelib() -> Path:
    """The site-packages of the interpreter's BASE environment (not a
    venv's own) — where torch's CUDA build ships the ``nvidia/*/lib``
    directories the runtime loads."""
    return Path(sysconfig.get_paths(
        vars={"base": sys.base_prefix, "platbase": sys.base_prefix})["purelib"])


class RuntimeParentWatch(threading.Thread):
    """Started in the runtime's child: when the converter process that
    started it is gone (the job was stopped), the child stops too instead
    of finishing its directory as an orphan."""

    def __init__(self) -> None:
        super().__init__(daemon=True, name="pdf2md-runtime-parent")
        self._parent = os.getppid()

    def run(self) -> None:
        while True:
            time.sleep(2)
            if os.getppid() != self._parent:
                os._exit(3)


class GpuRuntimeStatus(BaseModel):
    """What the pre-check found (:data:`GpuRuntimeState`)."""

    state: GpuRuntimeState
    python: Path
    problem: Optional[str] = None
    onnxruntime: Optional[str] = None
    seconds: float = 0.0
    checked_at: float = 0.0
    #: False when the card had no spare memory for the self-check's CUDA
    #: session: tier 1 passed (the runtime imports, has the provider) and
    #: the runtime may be handed off — its child decides about the card
    #: itself — but the session was not proven this time.
    cuda_verified: bool = True

    @property
    def available(self) -> bool:
        return self.state == "ok"

    def detail(self) -> Dict[str, Any]:
        """The status as a caution's ``detail``."""
        return {"python": str(self.python), "state": self.state,
                "problem": self.problem, "onnxruntime": self.onnxruntime,
                "check_seconds": self.seconds,
                "cuda_verified": self.cuda_verified}


class GpuRuntimeProbe(BaseModel):
    """The runtime's self-check, run in the runtime's own interpreter
    with the libraries :meth:`GpuRuntime.child_env` puts on its loader
    path."""

    timeout_s: float = Field(default=90.0, gt=0.0)

    def run(self, runtime: "GpuRuntime", *,
            allow_cuda: bool = True) -> GpuRuntimeStatus:
        """:data:`SELF_CHECK_CODE` in the runtime's interpreter;
        ``allow_cuda`` False skips its CUDA session (the card has no
        spare memory — see the constant's comment)."""
        env = runtime.child_env()
        env["PDF2MD_SELFCHECK_CUDA"] = "1" if allow_cuda else "0"
        done = subprocess.run(
            [str(runtime.python), "-c", SELF_CHECK_CODE], cwd=str(REPO_ROOT),
            env=env, capture_output=True, text=True,
            timeout=self.timeout_s, check=False)
        found: Dict[str, Any] = {}
        for line in done.stdout.splitlines():
            if line.startswith(_SELF_CHECK_MARK):
                found = json.loads(line[len(_SELF_CHECK_MARK):])
        session = found.get("session")
        # tier 2 passed, or tier 1 passed with tier 2 skipped for lack
        # of memory (the code exits 0 on exactly those two outcomes)
        healthy = done.returncode == 0 and session is not False
        return GpuRuntimeStatus(
            state="ok" if healthy else "broken", python=runtime.python,
            problem=None if healthy else (
                found.get("problem")
                or (done.stderr.strip().splitlines() or ["self-check gave no result"])[-1][:300]),
            onnxruntime=found.get("onnxruntime"),
            cuda_verified=(session is True))

    @staticmethod
    def run_self_check() -> int:
        """The self-check in THIS interpreter (the CLI's ``--self-check``
        — for a shell that already is inside the runtime)."""
        try:
            exec(compile(SELF_CHECK_CODE, "<pdf2md self-check>", "exec"),
                 {"__name__": "__main__"})
        except SystemExit as stop:
            return int(stop.code or 0)
        return 1


class SetupLock:
    """One set-up at a time per runtime: a lock file in the system temp
    directory, named after the runtime's home. A set-up that died leaves
    its lock; one older than ``stale_s`` is taken over. Use as a context
    manager — ``held`` says whether this process owns the set-up and
    ``error`` says why not (another set-up is running, or the lock could
    not be created); taking the lock never raises."""

    def __init__(self, runtime: "GpuRuntime",
                 stale_s: float = SETUP_LOCK_STALE_S) -> None:
        home = str(runtime.python.parent.parent.resolve())
        key = hashlib.sha1(home.encode()).hexdigest()[:12]
        self.path = Path(tempfile.gettempdir()) / f"pdf2md-gpu-runtime-{key}.lock"
        self.stale_s = stale_s
        self.held = False
        self.error: Optional[str] = None

    def __enter__(self) -> "SetupLock":
        for _ in range(2):
            try:
                os.close(os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                self.held, self.error = True, None
                return self
            except FileExistsError:
                try:
                    age = time.time() - self.path.stat().st_mtime
                except OSError:
                    continue          # released between the two calls — retry
                if age < self.stale_s:
                    self.error = "another set-up is running"
                    return self
                self.path.unlink(missing_ok=True)   # a set-up that died
            except OSError as exc:
                self.error = f"the set-up lock could not be created ({exc})"
                return self
        self.error = self.error or "the set-up lock is taken"
        return self

    def __exit__(self, *_exc: object) -> None:
        if self.held:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass


class GpuRuntimeInstaller(BaseModel):
    """(Re)builds the GPU runtime: a venv of this interpreter's
    environment carrying the pinned ``onnxruntime-gpu`` wheel, then the
    pre-check that proves it. Every step logs one line — the set-up's
    output is what an operator reads."""

    runtime: "GpuRuntime"
    version: str = Field(
        default_factory=lambda: os.environ.get(ONNXRUNTIME_GPU_ENV)
        or ONNXRUNTIME_GPU_VERSION)

    #: the CUDA libraries the runtime loads from this environment — each
    #: must be somewhere under ``<site-packages>/nvidia/*/lib``
    _REQUIRED_LIBS: ClassVar[tuple[str, ...]] = (
        "libcudart.so", "libcublas.so", "libcudnn.so")

    def cuda_libraries(self) -> List[Path]:
        """The ``nvidia/*/lib`` directories of this environment — the
        CUDA 13 / cuDNN 9 libraries torch's CUDA build ships."""
        nvidia = _base_purelib() / "nvidia"
        return [path for path in sorted(nvidia.glob("*/lib")) if path.is_dir()]

    def _check_prerequisites(self) -> Optional[str]:
        if shutil.which("nvidia-smi") is None:
            return ("no NVIDIA GPU driver on this host (nvidia-smi not found) — "
                    "there is nothing to set up")
        libs = self.cuda_libraries()
        missing = [name for name in self._REQUIRED_LIBS if not any(
            lib.joinpath(name + suffix).exists()
            for lib in libs for suffix in ("", ".13", ".12", ".11", ".10", ".9"))]
        if missing:
            return ("this environment lacks the CUDA libraries the runtime "
                    f"loads ({', '.join(missing)} under "
                    f"{_base_purelib() / 'nvidia'}/*/lib — "
                    "they ship with torch's CUDA build)")
        return None

    @staticmethod
    def _is_not_a_venv_location(home: Path) -> bool:
        """The venv is only ever created inside a directory of its own —
        never in, or above, the user's home (whatever the configured
        interpreter says)."""
        user_home = Path.home().resolve()
        resolved = home.resolve()
        return (resolved == Path("/")
                or resolved == user_home or resolved in user_home.parents)

    def install(self, *, force: bool = False) -> GpuRuntimeStatus:
        """Build (or rebuild) the runtime's venv and return its pre-check.
        ``force`` rebuilds a runtime that is still healthy."""
        home = self.runtime.python.parent.parent
        problem = self._check_prerequisites()
        if problem is None and self._is_not_a_venv_location(home):
            problem = (f"{home} is no place for the runtime's venv — set "
                       f"{GPU_PYTHON_ENV} to an interpreter inside a "
                       f"directory of the runtime's own")
        if problem:
            logger.warning("[pdf2md gpu runtime] set-up stopped: %s", problem)
            return GpuRuntimeStatus(state="broken", python=self.runtime.python,
                                    problem=problem)
        if home.exists() and not (force or home.joinpath("pyvenv.cfg").is_file()):
            problem = (f"{home} exists and is not a venv — not touching it "
                       f"(set {GPU_PYTHON_ENV} to another location)")
            logger.warning("[pdf2md gpu runtime] set-up stopped: %s", problem)
            return GpuRuntimeStatus(state="broken", python=self.runtime.python,
                                    problem=problem)
        logger.info("[pdf2md gpu runtime] set-up: creating the venv at %s "
                    "(system site-packages, cleared)", home)
        venv.EnvBuilder(with_pip=True, system_site_packages=True,
                        clear=True).create(str(home))
        logger.info("[pdf2md gpu runtime] set-up: installing "
                    "onnxruntime-gpu==%s (no dependencies)", self.version)
        done = subprocess.run(
            # a dropped download is retried here, not by re-running the
            # set-up (pip's own --retries covers a connection reset
            # between files; a wheel that fails mid-download starts over)
            [str(self.runtime.python), "-m", "pip", "install", "--no-deps",
             "--disable-pip-version-check", "--progress-bar", "off",
             "--retries", "10", "--timeout", "60",
             f"onnxruntime-gpu=={self.version}"],
            cwd=str(REPO_ROOT), check=False)
        if done.returncode != 0:
            problem = f"pip install onnxruntime-gpu=={self.version} exited {done.returncode}"
            logger.warning("[pdf2md gpu runtime] set-up failed: %s", problem)
            return GpuRuntimeStatus(state="broken", python=self.runtime.python,
                                    problem=problem)
        GpuRuntime.forget_status()
        return self.runtime.precheck()


class GpuRuntime(BaseModel):
    """The GPU runtime a converter hands its conversions to, and the
    pre-check / set-up that keep it honest."""

    python: Path

    #: the last pre-check of this process (a healthy one stands)
    _STATUS: ClassVar[Optional[GpuRuntimeStatus]] = None
    #: when this process last started the background set-up (None:
    #: never) — started again no sooner than ``SETUP_RESTART_S`` after
    _SETUP_AT: ClassVar[Optional[float]] = None
    #: the "runtime unavailable" caution this process recorded — at most one
    _CAUTIONED: ClassVar[bool] = False
    _HOST_GPU: ClassVar[Optional[bool]] = None

    # ------------------------------------------------------------ location
    @staticmethod
    def configured_python() -> Path:
        """The runtime's interpreter as configured — the environment
        variable's, else the default location."""
        return Path(os.environ.get(GPU_PYTHON_ENV)
                    or DEFAULT_GPU_PYTHON).expanduser()

    @classmethod
    def in_runtime(cls) -> bool:
        """Is THIS process the runtime's child?"""
        return os.environ.get(IN_RUNTIME_ENV) == "1"

    @classmethod
    def host_has_gpu(cls) -> bool:
        """Does this host have an NVIDIA GPU (``nvidia-smi -L`` lists one)?
        On a host without one the CPU lane is the expected lane — no
        caution, no set-up."""
        if cls._HOST_GPU is None:
            try:
                listed = subprocess.run(
                    ["nvidia-smi", "-L"], capture_output=True, text=True,
                    timeout=15, check=False)
                cls._HOST_GPU = listed.returncode == 0 and "GPU" in listed.stdout
            except (OSError, subprocess.SubprocessError):
                cls._HOST_GPU = False
        return cls._HOST_GPU

    # ----------------------------------------------------------- pre-check
    def precheck(self) -> GpuRuntimeStatus:
        """Is this runtime healthy? A cached healthy result stands; an
        unhealthy one is re-checked once ``PRECHECK_RETRY_S`` has passed
        (so a running crawler notices a runtime the background set-up
        has just finished)."""
        cached = GpuRuntime._STATUS
        if (cached is not None and cached.python == self.python
                and (cached.available
                     or time.time() - cached.checked_at < PRECHECK_RETRY_S)):
            return cached
        started = time.perf_counter()
        if not self.python.is_file():
            status = GpuRuntimeStatus(
                state="missing", python=self.python,
                problem=f"{self.python} does not exist")
        else:
            try:
                # the self-check's CUDA session needs memory too: with no
                # spare on the card it is skipped (tier 1 stands) — a
                # starved card is not a broken runtime
                allow_cuda = LaneVramBudget().self_check_allowed(
                    lane_vram_probe().free_bytes())
                status = GpuRuntimeProbe().run(self, allow_cuda=allow_cuda)
            except subprocess.TimeoutExpired:
                status = GpuRuntimeStatus(
                    state="broken", python=self.python,
                    problem="the runtime's self-check did not finish in time")
            except OSError as exc:
                status = GpuRuntimeStatus(
                    state="broken", python=self.python,
                    problem=f"could not start the runtime: {exc}")
        status.seconds = round(time.perf_counter() - started, 2)
        status.checked_at = time.time()
        GpuRuntime._STATUS = status
        return status

    @classmethod
    def forget_status(cls) -> None:
        GpuRuntime._STATUS = None

    # ------------------------------------------------- resolve + set-up
    @classmethod
    def resolve(cls, device: LayoutDevice, *,
                auto_setup: bool = True) -> Optional["GpuRuntime"]:
        """The runtime a converter asking for ``device`` may hand off
        to, or None — the config says cpu, this process is itself the
        runtime, or the pre-check failed (then: a caution on a GPU host,
        the background set-up when ``auto_setup``, and the capped CPU
        lane in this process)."""
        if device == "cpu" or cls.in_runtime():
            return None
        runtime = cls(python=cls.configured_python())
        before = cls._STATUS
        status = runtime.precheck()
        if status.available:
            logger.info("[pdf2md] GPU runtime ready: %s (onnxruntime-gpu %s, "
                        "self-check %.1fs%s)", runtime.python,
                        status.onnxruntime, status.seconds,
                        "" if status.cuda_verified else
                        " — the CUDA session was not built: no spare VRAM on "
                        "the card; the child decides about the card itself")
            return runtime
        if status is before:
            # the cached verdict of a check made moments ago — already
            # logged, recorded and (maybe) being set up
            return None
        cls._unavailable(runtime, status, auto_setup)
        return None

    @classmethod
    def _unavailable(cls, runtime: "GpuRuntime", status: GpuRuntimeStatus,
                     auto_setup: bool = True) -> None:
        """A runtime that failed its pre-check: the log line, the WARNING
        caution and the background set-up (a host with no NVIDIA GPU gets
        the log line only — there the CPU is the expected lane)."""
        if not cls.host_has_gpu():
            logger.info("[pdf2md] no NVIDIA GPU on this host — the layout "
                        "models run on the CPU, capped")
            return
        note = runtime.start_setup() if auto_setup else \
            "the background set-up is switched off (gpu_auto_setup)"
        logger.warning("[pdf2md] GPU runtime %s (%s) — the layout models run "
                       "on the CPU, capped; %s", status.state,
                       status.problem, note)
        cls._caution_unavailable(status, note)

    @classmethod
    def _caution_unavailable(cls, status: GpuRuntimeStatus, setup: str) -> None:
        """The WARNING row of a missing / broken runtime (once per
        process; the tab's own dedupe folds the processes together)."""
        if cls._CAUTIONED:
            return
        cls._CAUTIONED = True
        _record_caution(
            "warning",
            f"PDF layout: GPU runtime {status.state} — reports convert on "
            f"the capped CPU ({status.python})",
            _CAUTION_MISSING,
            {**status.detail(), "setup": setup,
             "effect": "the layout models run on the CPU, one thread"})

    def start_setup(self) -> str:
        """Start the set-up script detached — at most once per
        ``SETUP_RESTART_S`` per process (the script's own lock makes it
        once per host). Returns the note the log and the caution carry."""
        now = time.time()
        if (GpuRuntime._SETUP_AT is not None
                and now - GpuRuntime._SETUP_AT < SETUP_RESTART_S):
            return "its set-up was already started by this process"
        script = REPO_ROOT / SETUP_SCRIPT
        if not script.is_file():
            return f"no set-up script at {script}"
        GpuRuntime._SETUP_AT = now
        try:
            log_path = REPO_ROOT / SETUP_LOG
            log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(log_path, "ab") as log:
                subprocess.Popen(
                    ["bash", str(script), "--if-missing"], cwd=str(REPO_ROOT),
                    stdin=subprocess.DEVNULL, stdout=log,
                    stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as exc:
            GpuRuntime._SETUP_AT = None
            return f"the set-up could not start ({exc})"
        return f"its set-up runs in the background ({SETUP_SCRIPT}, log {SETUP_LOG})"

    def recheck(self) -> GpuRuntimeStatus:
        """The pre-check run again now, whatever the cache says."""
        GpuRuntime.forget_status()
        return self.precheck()

    # ----------------------------------------------------------- hand-off
    def child_env(self) -> Dict[str, str]:
        """The child's environment: this process's, the runtime marker,
        the host thread pools at one thread (they are sized when their
        libraries load, i.e. in a process that has not imported numpy
        yet), and the CUDA / cuDNN libraries torch's CUDA build ships on
        the loader path."""
        env = dict(os.environ)
        env[IN_RUNTIME_ENV] = "1"
        for name in BLAS_THREAD_ENV:
            env[name] = "1"
        libs = [str(path) for path in sorted(_base_purelib().glob("nvidia/*/lib"))
                if path.is_dir()]
        if libs:
            inherited = env.get("LD_LIBRARY_PATH")
            env["LD_LIBRARY_PATH"] = os.pathsep.join(
                libs + [inherited] if inherited else libs)
        return env

    def convert(self, path: Path, config: PdfToMdConfig, *,
                force: bool) -> bool:
        """Run *path*'s conversion (a PDF file or a directory of them)
        in the runtime. True when the child completed (exit 0 — on the
        card or, if the child found none spare, on the capped CPU inside
        the runtime, :mod:`.vram_lane`); False when it could not start or
        failed — the caller then converts in this process, and the
        failure is a caution (ERROR). A child that gives the card up
        under pressure (exit ``EXIT_YIELD``) is replaced by a fresh one
        after ``YIELD_RETRY_S``, at most ``MAX_YIELDS`` times; a card
        that stays busy hands the rest to this process's CPU lane."""
        logger.info("[pdf2md] GPU runtime: %s converts %s (%s)",
                    self.python, path, config.mode)
        try:
            done = self._run_child(path, config, force=force)
            yields = 0
            while done.returncode == EXIT_YIELD and yields < MAX_YIELDS:
                # the child gave the card up under pressure: leave the
                # other tenant the memory for a moment, then a FRESH
                # child takes what is left of the directory (cache-first)
                # and decides about the card again — CPU if it is still busy
                yields += 1
                logger.info("[pdf2md] the GPU lane gave the card up on %s — "
                            "handing the rest to a fresh child in %.0fs "
                            "(attempt %d of %d)", path, YIELD_RETRY_S, yields,
                            MAX_YIELDS)
                time.sleep(YIELD_RETRY_S)
                done = self._run_child(path, config, force=force)
        except OSError as exc:
            self._failed(path, f"could not start the runtime: {exc}",
                         config.gpu_auto_setup)
            return False
        if done.returncode == EXIT_YIELD:
            # still under pressure after MAX_YIELDS: the rest of the
            # directory converts in this process, on the capped CPU lane
            logger.warning("[pdf2md] the card stayed busy for %s — the rest "
                           "converts in this process (CPU, capped)", path)
            return False
        if done.returncode != 0:
            self._failed(path, f"the runtime child exited {done.returncode}",
                         config.gpu_auto_setup)
            return False
        return True

    def _run_child(self, path: Path, config: PdfToMdConfig, *,
                   force: bool) -> "subprocess.CompletedProcess":
        """Start the runtime's child on *path* and wait for it. The child
        runs from the repository root, so *path* is handed over absolute."""
        argv = [str(self.python), "-u", "-m", "_common.pdf_to_md",
                str(Path(path).resolve()), "--config-stdin"]
        if force:
            argv.append("--force")
        return subprocess.run(
            argv, input=config.model_copy(
                update={"layout_device": "cuda"}).model_dump_json(),
            text=True, cwd=str(REPO_ROOT), env=self.child_env(),
            check=False)

    @property
    def healthy(self) -> bool:
        """The last pre-check's verdict on THIS runtime."""
        status = GpuRuntime._STATUS
        return (status is not None and status.python == self.python
                and status.available)

    def _failed(self, path: Path, problem: str, auto_setup: bool) -> None:
        """A hand-off that did not complete. The pre-check runs again
        right here: a runtime that passes is fine and the PDF is what
        failed (a log line — the capped CPU lane reports on the file
        itself); one that does not is a caution (ERROR for this hand-off,
        plus the WARNING and the background set-up of a missing runtime —
        a runtime removed under a running converter is recovered the same
        way as one missing at start; the caller then lets go of it)."""
        health = self.recheck()
        if health.available:
            logger.warning("[pdf2md] %s on %s and the runtime is "
                           "healthy — the file, not the runtime; "
                           "converting in this process (CPU, capped)",
                           problem, path)
            return
        self._caution_failed(path, f"{problem}; the pre-check now says "
                                   f"{health.state}: {health.problem}")
        GpuRuntime._unavailable(self, health, auto_setup)

    @classmethod
    def _caution_failed(cls, path: Path, problem: str) -> None:
        logger.warning("[pdf2md] GPU runtime failed on %s — %s; the rest "
                       "converts in this process (CPU, capped)", path, problem)
        _record_caution(
            "error",
            f"PDF layout: the GPU runtime failed on {path.name} — converted "
            f"on the capped CPU",
            _CAUTION_FAILED, {"path": str(path), "problem": problem})


class GpuRuntimeCli:
    """``python -m _common.pdf_to_md.gpu_runtime_cli`` — the engine under
    ``scripts/pdf_gpu_runtime_setup.sh`` (and runnable on its own)."""

    def __init__(self, argv: List[str]) -> None:
        parser = argparse.ArgumentParser(
            prog="python -m _common.pdf_to_md.gpu_runtime_cli",
            description="The PDF layout engine's GPU runtime: pre-check "
                        "and (re)build.")
        action = parser.add_mutually_exclusive_group()
        action.add_argument("--check", action="store_true",
                            help="pre-check only (exit 0 when healthy)")
        action.add_argument("--setup", action="store_true",
                            help="(re)build even when healthy, then pre-check")
        action.add_argument("--if-missing", action="store_true",
                            help="pre-check; (re)build only when it fails "
                                 "(the default)")
        action.add_argument("--self-check", action="store_true",
                            help="internal: the runtime's self-check in THIS "
                                 "interpreter")
        parser.add_argument("--python", default=None,
                            help=f"the runtime's interpreter (default: "
                                 f"${GPU_PYTHON_ENV}, else {DEFAULT_GPU_PYTHON})")
        self.args = parser.parse_args(argv)

    def run(self) -> int:
        if self.args.self_check:
            return GpuRuntimeProbe().run_self_check()
        if self.args.python:
            os.environ[GPU_PYTHON_ENV] = self.args.python
        if GpuRuntime.in_runtime():
            print("[pdf2md gpu runtime] this process IS the runtime — nothing to set up")
            return 0
        if not GpuRuntime.host_has_gpu():
            # the CPU is the expected lane there — not a failure
            print("[pdf2md gpu runtime] no NVIDIA GPU on this host — "
                  "nothing to set up")
            return 0
        runtime = GpuRuntime(python=GpuRuntime.configured_python())
        status = runtime.precheck()
        print(f"[pdf2md gpu runtime] pre-check {status.state}: {status.python}"
              + (f" — {status.problem}" if status.problem else "")
              + f" (onnxruntime {status.onnxruntime}, {status.seconds}s"
              + ("" if status.cuda_verified else
                 "; the CUDA session was not built — no spare VRAM on the card")
              + ")")
        if self.args.check or (status.available and not self.args.setup):
            print("[pdf2md gpu runtime] healthy — nothing to do"
                  if status.available else "[pdf2md gpu runtime] not healthy")
            return 0 if status.available else 1
        with SetupLock(runtime) as lock:
            if not lock.held:
                print(f"[pdf2md gpu runtime] {lock.error} — leaving the "
                      f"set-up to it")
                return 0
            print(f"[pdf2md gpu runtime] set-up starts at "
                  f"{time.strftime('%Y-%m-%d %H:%M:%S')} (pid {os.getpid()})")
            status = GpuRuntimeInstaller(runtime=runtime).install(
                force=self.args.setup)
        print("PDF2MD_RUNTIME_STATUS " + json.dumps(
            status.model_dump(), default=str))
        if status.available:
            print("[pdf2md gpu runtime] set-up done — the runtime is healthy")
            return 0
        logger.warning("[pdf2md gpu runtime] set-up FAILED — %s", status.problem)
        _record_caution(
            "error",
            "PDF layout GPU runtime: the set-up failed — reports convert "
            "on the capped CPU",
            _CAUTION_SETUP,
            {**status.detail(), "setup_script": SETUP_SCRIPT,
             "log_context": {"file": SETUP_LOG, "keyword": "FAILED"}},
            service=SETUP_SERVICE)
        return 1
