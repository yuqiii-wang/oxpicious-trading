"""server_cluster._common.exit_code_marker — a job child's true exit
code, left behind for whoever re-attaches it.

A child that outlives the area server that spawned it (a stale-code
restart of the server mid-run) is re-attached by the restarted server's
registry under its original tag, but it is no longer that server's own
process: its exit code cannot be reaped, and the heartbeat's audit trail
keeps only the normal / abnormal fact — ``sys.exit(1)`` and a resource
deferral's ``raise SystemExit(11)`` both close their audit rows as a
NORMAL exit. So the child records the code itself.

Two parties share this module: the child-side startup hook
(``server_cluster/_common/child_exit_hook/sitecustomize.py`` — wraps
``runpy._run_module_as_main``, the function ``python -m`` runs) calls
:meth:`ExitCodeMarker.write` on the way out; the area server's
``RunRegistry`` (:mod:`server_cluster._common.run_registry`) calls
:meth:`ExitCodeMarker.read` once a re-attached pid is gone. Same
directory and file contract as the heartbeat's planned-stop markers
(``<tempdir>/oxpicious-trading-locks`` — one ``<kind>-<pid>.marker``
file per pid, two lines: the value, the write time, age-checked against
pid reuse). Best effort on both sides: a missing marker only degrades
that one exit to "unknown", never a failure of the child or the server.

Only registry jobs write markers (``ProcessManager.spawn(exit_marker=True)``):
residents and daemons are spawned without the hook, so the directory
does not collect one stale file per restart.
"""
from __future__ import annotations

import tempfile
import time
from pathlib import Path

MARKER_DIRNAME = "oxpicious-trading-locks"
_PREFIX = "exit-code-"

# A marker older than this no longer speaks for the pid it names. The
# registry consumes a marker within one sweep of the exit, or at its
# restart adoption — generous like the run ledger's own max age, since
# a child may exit while its server is down.
MAX_AGE_S = 7 * 24 * 3600.0


class ExitCodeMarker:
    """``<tempdir>/oxpicious-trading-locks/exit-code-<pid>.marker`` —
    the code the process ``pid`` exited with, and when it was written."""

    def __init__(self, pid: int) -> None:
        self.pid = pid

    @staticmethod
    def directory() -> Path:
        return Path(tempfile.gettempdir()) / MARKER_DIRNAME

    @property
    def path(self) -> Path:
        return self.directory() / f"{_PREFIX}{self.pid}.marker"

    def write(self, code: int) -> None:
        """Record THIS process's exit code. Best effort — never raises
        (it runs on the child's way out, with nothing left to report
        to): a failed write only degrades that one exit to "unknown"."""
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(f"{code}\n{time.time()}\n",
                                 encoding="utf-8")
        except OSError:
            pass

    def read(self, max_age_s: float = MAX_AGE_S) -> int | None:
        """The code the process ``pid`` exited with — None when it left
        no marker, an unreadable one, or one too old to trust. Consumes
        the marker either way."""
        try:
            rows = self.path.read_text(encoding="utf-8").splitlines()
            code = int(rows[0])
            stamped = float(rows[1]) if len(rows) > 1 else 0.0
        except (OSError, ValueError, IndexError):
            return None
        finally:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass
        if time.time() - stamped > max_age_s:
            return None
        return code

    @staticmethod
    def code_of(system_exit: BaseException) -> int:
        """The interpreter's own exit status for a ``SystemExit``: its
        code when that is an int, 0 for ``None`` (a bare ``sys.exit()``),
        1 for a message (the interpreter prints it and exits 1)."""
        code = getattr(system_exit, "code", 0)
        if code is None:
            return 0
        if isinstance(code, int):
            return code
        return 1
