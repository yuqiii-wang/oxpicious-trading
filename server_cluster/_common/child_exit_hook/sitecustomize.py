"""sitecustomize — the area servers' child-startup hook (``python -m`` jobs).

A job child that outlives the area server that spawned it (a stale-code
restart of the server mid-run) is re-attached by the restarted server's
registry under its original tag — but it is no longer that server's own
process, so its exit code cannot be reaped, and the heartbeat's audit
trail keeps only the normal / abnormal fact (``sys.exit(1)`` and a
resource deferral's ``raise SystemExit(11)`` both close their audit rows
as a NORMAL exit). So the child leaves its true code behind itself:
this hook wraps ``runpy._run_module_as_main`` — the function
``python -m`` runs — and on the way out writes the pid-keyed exit-code
marker the restarted server's registry reads when the pid is gone
(:class:`server_cluster._common.exit_code_marker.ExitCodeMarker`).

Loaded ONLY into the registry jobs the area servers spawn:
``ProcessManager.spawn(exit_marker=True)`` puts this directory first on
the child's ``PYTHONPATH`` and sets ``OXPICIOUS_EXIT_MARKER=1``;
residents and daemons are spawned without it. Hence the rules for this
file: a bare top-level module (``site`` imports ``sitecustomize`` by
name — it is not a package), never raising (an error here would fail
every job at start), and import-light (it runs before each job's own
imports; it needs only ``runpy``, ``signal`` and ``os``).
"""
from __future__ import annotations

import os
import runpy
import signal
import sys
from collections.abc import Callable
from pathlib import Path

_RUN_MODULE = "_run_module_as_main"
_FLAG_ENV = "OXPICIOUS_EXIT_MARKER"


class RunpyExitHook:
    """Wraps ``runpy._run_module_as_main`` so a ``-m`` run's exit
    status is recorded before the interpreter leaves: the hook sees the
    ``SystemExit`` that every ``sys.exit(n)`` / ``raise SystemExit(n)``
    and every completed ``main()`` turns into — exactly the code the
    interpreter then exits with, which no atexit handler can read."""

    def __init__(self, pid: int) -> None:
        self._pid = pid

    def install(self) -> bool:
        """Wrap the ``-m`` entry point once. False when the marker
        module cannot be imported or runpy has no such attribute (a
        different interpreter layout) — the hook then simply stays off
        and re-attached exits degrade to "unknown" (one stderr line
        says so, in the job's own log)."""
        try:
            # A ``-m`` child gets its working directory (the repo root)
            # on sys.path only AFTER the site import — i.e. after this
            # hook runs — so the repo root is put there by hand for the
            # one import below; the child adds the same entry itself a
            # moment later.
            repo_root = Path(__file__).resolve().parents[3]
            if str(repo_root) not in sys.path:
                sys.path.insert(0, str(repo_root))
            from server_cluster._common.exit_code_marker import (
                ExitCodeMarker,
            )

            marker = ExitCodeMarker(self._pid)
        except Exception as exc:  # noqa: BLE001 — a job must start
            print(f"[exit-marker] startup hook not installed ({exc!r})",
                  file=sys.stderr, flush=True)
            return False
        found = getattr(runpy, _RUN_MODULE, None)
        if found is None or getattr(found, "_exit_code_hook", False):
            return False
        original: Callable[[str, bool], object] = found

        def _run_module_as_main(mod_name: str,
                                alter_argv: bool = False) -> object:
            code = 0
            try:
                return original(mod_name, alter_argv)
            except SystemExit as exc:
                code = ExitCodeMarker.code_of(exc)
                raise
            except KeyboardInterrupt:
                code = 128 + int(signal.SIGINT)  # the interpreter's own
                raise
            except BaseException:
                code = 1  # an unhandled exception exits 1
                raise
            finally:
                marker.write(code)

        _run_module_as_main._exit_code_hook = True  # type: ignore[attr-defined]
        setattr(runpy, _RUN_MODULE, _run_module_as_main)
        return True


def _install() -> None:
    if os.environ.get(_FLAG_ENV) != "1":
        return  # not a registry job — nothing to record
    RunpyExitHook(os.getpid()).install()


try:
    _install()
except BaseException:  # noqa: BLE001 — never break a child's start
    pass
