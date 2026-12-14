"""gating — the scheduled-download cadence gates.

Shared by the services that self-gate their scheduled runs off
``monitor.service_audit`` (the SSE stock PE anchor crawl's weekly gate,
the CSIndex index-PE weekly gate): the gate clock is the service's own
last NORMAL exit, so a renamed service starts fresh (first run proceeds
by design) and a failed run never advances the cadence.

THROTTLE BACKOFF — T+1 (user-directed 2026-12-05: "if last time got 429
or 400 or other err that repeatedly failed indicative of too many
requests, wait t+1 day to start again"). The proxy swallows request
failures (it logs and audits them; the caller sees ``None``), so a
rate-limited sweep used to run to its end and EXIT NORMAL — satisfying
the weekly gate for six more days while the codes it never fetched
stayed a week behind. This module is the downloads side of the rule;
the ledger every start reads is :mod:`_common.throttle_backoff`:

  * a run whose requests ``repeatedly failed`` in the over-requesting
    pattern (:class:`ThrottleVerdict`, judged off the proxy's
    :class:`~downloads._common.data_definitions.request_tally.RequestTally`)
    STOPS at the verdict instead of paying its remaining requests into a
    source that is rejecting them;
  * it then records itself a throttled exit (:func:`note_throttled_exit`)
    — ``monitor.service_audit.exit_reason`` ``'source throttled: ...'``;
    the exit's China date is day T, and the service's next start is held
    until T+1 (:class:`~_common.throttle_backoff.ThrottleBackoff`,
    whichever surface fires it). The T+1 start is the retry: the weekly
    gate above stands aside for it;
  * a throttled exit is NON-normal for the weekly sweeps, so it advances
    neither that weekly gate nor the arrangement's calendar (the step
    stays due — the chain re-spawns it the next night) nor the
    non-daily freshness checks. A start the backoff HOLDS is a
    non-normal no-op for them too (:func:`note_backoff_hold`): a normal
    exit would itself reset the weekly clock and mark the arrangement
    done for another week;
  * ``downloads.stock.sse.pe_latest`` is the one exception: it rides
    ``downloads_daily``, whose services the nightly stage gate judges by
    "a normal exit since the arrangement" — a non-normal exit there
    re-runs the tier and then BLOCKS the builds — so both its throttled
    run and its held start exit normal, the marker riding
    ``exit_reason`` only; its next nightly start is T+1 anyway, and its
    caution row is raised here instead of by the heartbeat's
    abnormal-stop path;
  * ``--force`` (and the sse.pe ``--code`` probe) bypass the backoff
    like the weekly gate — an explicit operator run.
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel

from _common.throttle_backoff import (  # noqa: F401 — re-exported for the entry points
    BACKOFF_EXIT_PREFIX,
    CHINA_TZ,
    THROTTLE_EXIT_PREFIX,
    ThrottleBackoff,
    china_today,
    fetch_view_row,
)
from downloads._common.data_definitions.request_tally import RequestTally

_DAYS_SINCE_NORMAL_EXIT_VIEW = (
    "downloads/_common/gating/days_since_last_normal_exit")

# "Repeatedly failed" — the verdict's floors (ThrottleVerdict): this many
# throttle-coded answers anywhere in a run, or this long a trailing run of
# failures of any kind. A healthy sweep stays far below both (the three PE
# services' 2026-11-16..12-04 audit: no throttle-coded answer at all, and
# at most 4 failed of 2,897 requests on any day).
THROTTLE_CODED_MIN = 3
CONSECUTIVE_FAILURE_MIN = 10


def days_since_last_normal_exit(service: str) -> Optional[float]:
    """Calendar days since the service's last NORMAL exit in
    monitor.service_audit — the cadence gate's clock. None = never ran
    normally (the current run's still-open audit row is excluded by the
    view's ``ended_at IS NOT NULL`` filter). A throttled run and a
    backoff-held start are recorded non-normal, so neither advances it."""
    row = fetch_view_row(_DAYS_SINCE_NORMAL_EXIT_VIEW, service=service)
    if row is None or row["days_idle"] is None:
        return None
    return float(row["days_idle"])


class ThrottleVerdict(BaseModel):
    """Whether one run's requests ``repeatedly failed`` in the pattern of
    a source rejecting the request volume — judged off the proxy's
    :class:`RequestTally` while a sweep runs (stop at the verdict) and
    once more when it ends (record the exit). Never tripped by a healthy
    sweep's scattered one-off failures, nor by a source that answers
    "no data" with HTTP 200 (an empty result is not a failed request)."""

    throttled: bool
    rule: str = ""
    reason: str = ""

    @classmethod
    def from_tally(cls, tally: RequestTally) -> "ThrottleVerdict":
        """The verdict for a run that made the requests in ``tally``."""
        rule = cls._rule(tally)
        if rule is None:
            return cls(throttled=False)
        return cls(
            throttled=True, rule=rule,
            reason=(f"{rule}: {tally.status_line()}; failed {tally.failed} "
                    f"of {tally.total} requests; {tally.blocked_skips} "
                    f"withheld on a blocked host"))

    @staticmethod
    def _rule(tally: RequestTally) -> Optional[str]:
        """The first rule the tally trips, else None (a clean run).

        (a) a storm of throttle-coded answers — a 400 storm never trips
            the host tracker (only 403/429 do), so every remaining item
            would keep paying one request into it;
        (b) one throttle-coded answer and the host tracker then withheld
            the rest — the 403/429 case, where the block cuts the sweep;
        (c) any other error class that keeps failing — a source that went
            away or started rejecting mid-sweep.
        """
        if tally.throttle_coded >= THROTTLE_CODED_MIN:
            return (f"{THROTTLE_CODED_MIN}+ throttle-coded answers "
                    "(400/403/429)")
        if tally.throttle_coded >= 1 and tally.blocked_skips >= 1:
            return "host blocked after a throttle-coded answer (400/403/429)"
        if tally.consecutive_failed >= CONSECUTIVE_FAILURE_MIN:
            return f"{CONSECUTIVE_FAILURE_MIN} consecutive failures"
        return None

    @property
    def exit_reason(self) -> str:
        """The audit trail's exit_reason of a run that ended throttled."""
        return f"{THROTTLE_EXIT_PREFIX}: {self.reason}"


def note_throttled_exit(
    service: str, verdict: ThrottleVerdict, *, normal: bool,
) -> None:
    """Record a run that ended source-throttled: its audit row's
    exit_reason carries the throttle marker (the backoff's ledger) and —
    unless ``normal`` (the pe_latest exception, see the module docstring)
    — the exit is non-normal, so the heartbeat's abnormal-stop path also
    raises the caution. A ``normal`` throttled exit raises its own
    warning row here: the Cautions tab keeps one line per service
    (deduped), saying why the sweep stopped and when it may start again."""
    from _common.service_heartbeat import note_exit  # lazy: the downloads entries' cheap-import convention

    if normal:
        from _common.caution_log import record_service_error

        record_service_error(
            f"{service} source throttled — sweep stopped early, next "
            f"start not before T+1: {verdict.reason}",
            dedupe_key=f"throttled:{service}",
            detail={"service": service, "rule": verdict.rule,
                    "reason": verdict.reason},
            service=service, severity="warning")
    note_exit(verdict.exit_reason, normal=normal)


def note_backoff_hold(backoff: ThrottleBackoff, *, normal: bool) -> None:
    """Record a start the throttle backoff HELD (a no-op). Non-normal for
    the weekly sweeps — the audit row must not read as their success; a
    plain normal exit for ``normal`` (pe_latest), with the hold noted in
    the reason text after ``process exit`` so it never enters the ledger
    as a throttle day."""
    from _common.service_heartbeat import note_exit  # lazy: same convention

    if normal:
        note_exit(f"process exit ({backoff.backoff_reason()})", normal=True)
    else:
        note_exit(backoff.backoff_reason(), normal=False)
