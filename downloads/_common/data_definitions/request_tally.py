"""RequestTally — one run's request-outcome counters, kept by AntiBotProxy.

Every request taken through :class:`downloads._common.net.AntiBotProxy`
lands here exactly once, by its outcome, so a run can be JUDGED when it
ends instead of merely exiting: the proxy swallows 4xx/5xx/transport
failures (it logs and audits them, the caller sees ``None``), which left
a rate-limited sweep indistinguishable from a clean one at the process
boundary (2026-12-05: a throttled PE sweep exited "normal" and satisfied
its weekly gate). The throttle verdict that reads this tally is
:class:`downloads._common.gating.ThrottleVerdict`.
"""
from __future__ import annotations

from typing import Dict, Optional

from pydantic import BaseModel, Field

# HTTP answers that mean the SOURCE is rejecting the request volume rather
# than reporting a per-resource miss: 429 Too Many Requests, 403 (the WAF
# block answer, alongside the host tracker's own 403/429), and 400 — the
# anti-bot challenge answer some exchanges return instead of 403. A 404
# stays out (a legitimate per-resource miss — the host tracker's rule).
THROTTLE_STATUS_CODES = frozenset({400, 403, 429})


class RequestTally(BaseModel):
    """Per-proxy counters over the requests of one run (HTTP layer).

    ``total`` counts the requests that reached the wire; ``blocked_skips``
    counts the ones the host tracker withheld after a block answer (no
    request was made). ``by_status`` is the raw HTTP status histogram of
    the wire requests (``"none"`` = no response — transport error /
    timeout). ``consecutive_failed`` is the trailing run of failures —
    a source that goes away or starts rejecting mid-sweep trips it, while
    scattered one-off failures never do.
    """

    ok: int = 0
    failed: int = 0
    # Failed requests answered a THROTTLE_STATUS_CODES status.
    throttle_coded: int = 0
    # Requests withheld by the host tracker (the host stood blocked).
    blocked_skips: int = 0
    consecutive_failed: int = 0
    by_status: Dict[str, int] = Field(default_factory=dict)

    @property
    def total(self) -> int:
        """Requests that reached the wire (withheld ones excluded)."""
        return self.ok + self.failed

    def record(self, status_code: Optional[int], *, failed: bool) -> None:
        """Count one request's outcome."""
        key = str(status_code) if status_code is not None else "none"
        self.by_status[key] = self.by_status.get(key, 0) + 1
        if failed:
            self.failed += 1
            self.consecutive_failed += 1
            if status_code in THROTTLE_STATUS_CODES:
                self.throttle_coded += 1
        else:
            self.ok += 1
            self.consecutive_failed = 0

    def record_blocked(self) -> None:
        """Count a request the host tracker withheld (no wire request)."""
        self.blocked_skips += 1

    def reclassify_failed(self, status_code: Optional[int]) -> None:
        """Turn the response just returned through the proxy into a
        failure — the caller inspected it and found it unusable (an
        error HTML page served with HTTP 200, an API body carrying an
        error code). ``status_code`` is the code the failure is counted
        as (None = no status — a body-level error); ``by_status`` keeps
        the wire status the response actually had."""
        if self.ok > 0:
            self.ok -= 1
        self.failed += 1
        self.consecutive_failed += 1
        if status_code in THROTTLE_STATUS_CODES:
            self.throttle_coded += 1

    def status_line(self, limit: int = 6) -> str:
        """The histogram as one token, most frequent first —
        ``200×290 429×5 400×2`` (the verdict's evidence line)."""
        top = sorted(self.by_status.items(), key=lambda kv: (-kv[1], kv[0]))
        return " ".join(f"{status}×{count}" for status, count in top[:limit])
