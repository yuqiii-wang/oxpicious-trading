"""server_cluster.maintainer.cache_drop — the cache-watermark drop
EXECUTOR face of the maintainer (2026-12 migration).

The cache action moved off the root boot-loop (the former
scripts/wsl_cache_watchdog.sh, retired): the monitor area's
``database.computer_monitor`` resident is now the CONDITION TRIGGER —
it samples memory every pass and, when non-free use crosses the high
watermark (75%, resting at 65%), POSTs here. This executor performs the
ACTION: one bounded run of the root helper
(/usr/local/bin/oxpicious-cache-drop.sh — the verbatim copy of
scripts/cache_drop_helper.sh, the boot-hook deployment pattern) under
``sudo -n`` — the ONE sudoers NOPASSWD entry
(/etc/sudoers.d/oxpicious-cache-drop) grants exactly that file to yuqi
(a yuqi-writable script under sudo would be a root shell).

The helper holds no policy (stepped ``memory.reclaim … swappiness=0``
until the requested rest point / floor / cap, then compaction) and
answers ONE JSON line — which this endpoint parses and returns as the
response. ``ok: false`` rides a 200 (never a 5xx): the trigger's row
state machine (reclaiming → ok | degraded | stale) keys off the
response body, and an executor failure must reach it verbatim, not
collapse into the API error handler's caution.

The sync ``def`` endpoint is deliberate (the run endpoints' rule): the
helper can take seconds to minutes (stepped reclaims + compaction), and
an async def would wedge the event loop — FastAPI runs sync endpoints
on the threadpool.
"""
from __future__ import annotations

import json
import logging
import subprocess
from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# The root-owned helper (the sudoers entry's exact target — keep in sync
# with /etc/sudoers.d/oxpicious-cache-drop).
HELPER_PATH = "/usr/local/bin/oxpicious-cache-drop.sh"

# Stepped reclaims + compaction are seconds-to-minutes; a hard stop at
# three minutes keeps the threadpool slot bounded.
_ACTION_TIMEOUT_S = 180.0

# Defaults mirror the helper's own (the trigger normally sends none of
# these — it fires and lets the helper rest at the watermark's low line).
_DEFAULT_UNTIL_PCT = 65
_DEFAULT_FLOOR_BYTES = 268_435_456     # 256 MiB
_DEFAULT_STEP_BYTES = 1_073_741_824    # 1 GiB


class CacheDropRequest(BaseModel):
    """One drop request — every bound optional, helper defaults apply."""

    until_pct: int = Field(
        default=_DEFAULT_UNTIL_PCT, ge=1, le=99,
        description="rest when non-free memory drops to this pct")
    floor_bytes: int = Field(
        default=_DEFAULT_FLOOR_BYTES, ge=0,
        description="never reclaim below this much reclaimable cache")
    step_bytes: int = Field(
        default=_DEFAULT_STEP_BYTES, ge=1,
        description="per-step memory.reclaim request size")
    max_bytes: int = Field(
        default=0, ge=0,
        description="hard cap on total bytes this run drops; 0 = none")


class CacheDropResponse(BaseModel):
    """The helper's JSON result, verbatim where it answered. ok=false
    carries the executor's own failure (sudo refused, helper missing,
    unparseable output) in error — the trigger records degraded."""

    ok: bool
    helper: str = HELPER_PATH
    start_pct: Optional[int] = None
    final_pct: Optional[int] = None
    bytes_reclaimed: Optional[int] = None
    steps: Optional[int] = None
    error: Optional[str] = None


def _run_helper(req: CacheDropRequest) -> CacheDropResponse:
    cmd = [
        "sudo", "-n", HELPER_PATH,
        "--until-pct", str(req.until_pct),
        "--floor-bytes", str(req.floor_bytes),
        "--step-bytes", str(req.step_bytes),
    ]
    if req.max_bytes > 0:
        cmd += ["--max-bytes", str(req.max_bytes)]
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True,
            timeout=_ACTION_TIMEOUT_S, check=False,
        )
    except FileNotFoundError:
        return CacheDropResponse(ok=False, error="sudo not on PATH")
    except subprocess.TimeoutExpired:
        return CacheDropResponse(
            ok=False,
            error=f"helper exceeded {_ACTION_TIMEOUT_S:.0f}s — killed")
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip().splitlines()
        return CacheDropResponse(
            ok=False,
            error=f"sudo exit {proc.returncode}: "
                  f"{tail[-1][:200] if tail else 'no output'}")
    # The contract is ONE JSON line on stdout — take the LAST non-empty
    # line (a stray sudo banner would only ever precede it).
    lines = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
    if not lines:
        return CacheDropResponse(ok=False, error="helper produced no output")
    try:
        doc = json.loads(lines[-1])
    except ValueError:
        return CacheDropResponse(
            ok=False, error=f"unparseable helper output: {lines[-1][:200]}")
    if not isinstance(doc, dict) or "ok" not in doc:
        return CacheDropResponse(
            ok=False, error=f"helper JSON lacks ok: {lines[-1][:200]}")
    return CacheDropResponse(
        ok=bool(doc.get("ok")),
        start_pct=doc.get("start_pct"),
        final_pct=doc.get("final_pct"),
        bytes_reclaimed=doc.get("bytes_reclaimed"),
        steps=doc.get("steps"),
        error=doc.get("error") or None,
    )


def build_cache_drop_router() -> APIRouter:
    router = APIRouter(tags=["cache-drop"])

    @router.post("/cache-drop", response_model=CacheDropResponse)
    def cache_drop(req: Optional[CacheDropRequest] = None) -> CacheDropResponse:
        """Run ONE bounded cache drop (the root helper under sudo -n).
        The trigger (database.computer_monitor) fires this when memory
        use crosses the high watermark; ok=false answers 200 — the
        response body IS the executor's verdict."""
        return _run_helper(req or CacheDropRequest())

    return router
