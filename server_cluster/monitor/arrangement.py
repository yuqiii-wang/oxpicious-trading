"""server_cluster.monitor.arrangement — the orchestration arrangement.

The freq-to-run already lives in the service_config static tree
(``database/sql/monitoring/static/service_config/<dotted.service>.json``
— ``freq``); this module derives the RUN / DON'T-RUN decision from it
and persists it as the durable arrangement
(``monitor.orchestration_task_state``) that the nightly chain consumes
and the Monitor UI's Orchestration page shows. The MAINTAINER arranges:
its nightly chain (``server_cluster/maintainer/pipeline.py``) posts each
tier with ``arrange: true``, so the orchestration runner SKIPS not-due
steps (state ``skipped_not_due``) instead of spawning them to internally
no-op off-cadence; a manual run's ``force`` bypasses the skipping.

THE DATA PRE-CHECK is the chain's gate for a service that declares one
(:mod:`.pre_check` — the git-reviewed tree
``database/sql/monitoring/static/orchestration_pre_checks/``): the
verdict is the service's DATA, not the calendar. (1) The DB table —
which of the latest closed sessions are absent from the service's data
table (the one its own pipeline gates on — never a stats.*_identity
table, which the stream pollers pre-write intraday); (2) the source
csv — whether an absent session's file is staged yet (a real, FINAL
file: past the validity floor, written at/after the close). A download
(fetch) RUNS when a session is absent and NOT staged; a build (load)
RUNS when it is absent and staged; an analysis / strategy (derive)
RUNS when its result table's pk lacks a session; data present
everywhere skips the step.
The reading is the row's ``basis``. Because the chain arranges each
tier right before running it, a tier's pre-check sees the tiers before
it (the builds' staged csv is the downloads tier's fresh output). One
arrangement pass runs at a time; a second one WAITS for it
(:data:`ARRANGE_WAIT_S`) rather than being refused — the chain reads a
refusal of its per-tier arrange as a conflict and aborts the chain on
it, and a manual pass holding the lock for a few seconds must never
cost a night's chain.

Services WITHOUT a pre-check keep the boundary rule below.

The rule is Shanghai-CALENDAR anchored per freq. ``daily`` carries
TWO boundaries (user-directed 2026-12-10 "daily skip/postpone only if
last run < 4 hr, not 24 hr", 2026-12-11 "should not it start from
17:00?", and 2026-12-11 "update 4hr to 1hr"):

- the STATE is the skip rule: a daily service is not_due ONLY while its
  last successful exit is younger than the rolling rerun window
  (:data:`_common.service_heartbeat.DAILY_RERUN_WINDOW` — 1h) — due
  again the moment that window elapses, whatever the wall clock. A
  chain / backfill pass may therefore re-run a daily service before its
  scheduled start (a post-midnight nightly tail D 00:35, the 07:15
  morning backfill D 07:34) — the start_time rollover this replaced
  (2026-12-06) held those a full day, and the window is far shorter
  than the ~24h driver cadence, so the alternating-days drift that
  rejected the 24h rolling form cannot recur.
- ``due_at`` is the SCHEDULED start
  (:func:`_common.service_heartbeat.daily_due_at`): the service's own
  ``start_time`` boundary after the last success, never earlier than
  the rerun window's end — the 17:00 service that last ran at 21:01 is
  next due at 17:00 tomorrow, not at 01:01. It is what the board shows
  as the next due and what the maintainer's proactive queue driver
  waits for; the start_time staggering also lives in the pre-check's
  expected-session rollover and source-csv validity floor
  (:mod:`.pre_check`) and in the maintainer's fire boundaries.
- a DAILY DOWNLOAD (``downloads.``) stands down on a NON-TRADING day
  (user-directed 2026-12-12 "for daily download tasks in orchestration,
  let skip weekend and public holiday (unless there is missing date and
  codes), daily only"): its calendar STATE reads not_due on a weekend /
  public holiday, and its ``due_at`` boundary never lands on one — a
  boundary that would rolls to the next trading day's same start_time.
  Nothing publishes on a non-trading day, so a calendar-due run would
  only re-fetch what the last trading day already fetched. The
  exception is the data pre-check: a DECLARED reading IS the verdict
  regardless of the day (missing sessions → due — the weekend
  backfill), so only calendar-basis services (no pre-check config)
  are held here. Daily non-download services are untouched (their
  nightly chain is trading-day gated already); so is every other freq.

A DUE VERDICT ON MISSING DATA HAS A MEMORY (user-directed 2026-12-13
"the maintainer can re-prioritize tasks and clear due status, etc, and
re-arrange to pick up tasks from to run queue"). The reading alone
re-armed a row at EVERY pass: a hole the source cannot serve (the SSE
EOD snapshot endpoint of 2026-12-08) sat in the to-run queue for good
and each pass sent its task out again. Two rules now apply to a row
that is due on missing data (db_missing / csv_present / csv_missing):

- CLEAR DUE STATUS — the row carries a per-gap ledger
  (:class:`GapLedger`, under ``missing_detail["gap"]``: when this gap —
  the reading's evidence, hashed — was first arranged due). Once the
  task has exited NORMALLY since then with the gap unchanged, the gap
  has PERSISTED through its clean run: the row is scheduled — not due
  again before its ``due_at`` (its next scheduled start, when the
  source may have the data) — the evidence kept. The schedule is for
  the QUEUE: the 10-minute queue driver and the board's to-run queue
  leave the row alone, while the CHAIN passes (the nightly chain, the
  07:15 backfill — the systematic retry points, where a
  late-publishing source's session lands) still retry it
  (:mod:`server_cluster.maintainer.task_driver`).
  The schedule lifts the moment anything can have changed: the reading
  changes (a new absent session is a new gap), or a task it depends on
  (service_config ``dependent_prev_task``) REPAIRED its data — exited
  normally after the dependent's own last success with its own reading
  no longer due on missing data. A dependency that merely ran and is
  still missing data re-arms nothing: the routine evening downloads
  must not send every hole-carrying downstream task out once more each
  day.
- RE-PRIORITIZE — while such a row IS due its stored ``priority``
  carries :data:`REPAIR_PRIORITY_BONUS` over its service_config rank:
  the to-run queue and the task engine's start order run repairs
  first. The give-way rank (read off service_config by the runner) is
  untouched.

The other freqs map to the next CALENDAR boundary after
the last successful exit (``monitor.service_audit`` normal exits):

- daily — not_due only inside the rerun window (above);
- weekly — due again 7 calendar days later;
- monthly / quarterly / semiannually / annually — due again at the
  next month / quarter / half-year / year start (the in-module cadence
  guards' semantics: a quarterly composition refreshes just after
  quarter start); the QUARTERLY boundary carries a one-week delay —
  2027-Jan-01 quarter → due 2027-Jan-08 (matched by the tasks' refresh
  window in ``downloads/_common/monthly.py``);
- once — satisfied by any success ever, never due again;
- occasionally / on_demand / unknown freq — no boundary, due
  every pass (the spawn decision is left to the step itself).

RESIDENTS (``is_resident`` services — always live, no freq) are NOT
arranged at all: a resident has no "when to run" verdict (it always
lives — the resident supervisor / ensure-up path owns its liveness), so
the arranger skips it and it holds no row in
``monitor.orchestration_task_state``. A resident that ALSO rides a tier
step (the stream poller's ``--options-eod`` pass in downloads_daily)
still SPAWNS every arranged pass — excluded from the arrangement means
never in the not-due skip set, not "never run"; the spawned child
dedupes onto the live resident through the heartbeat's max_parallel
claim (EXIT_ALREADY_RUNNING, counted OK).

Safeguard: a tier step WITHOUT its own service_config file (the
default.json fallback) is always arranged due — an unconfigured step
keeps the run-every-pass behavior instead of being silently skipped off
the default.json ``on_demand`` freq.

The board the UI shows (running / to-run queue / recently no need) is
classified at the data_viz API from this table joined against the live
heartbeat and the audit trail — GET /arrangement here is the raw rows.

Endpoints (sync ``def`` on purpose — one arrange pass is a quick grouped
read + bounded upsert batch on the threadpool, like the non-daily face):
 - ``GET  /arrangement``         — the current arrangement rows.
 - ``POST /arrangement/refresh`` — one pass over every tier file (a
   body ``{"tiers": [...]}`` narrows it to those).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from _common.db_commons import get_db_connection_async
from _common._holidays_and_weekdays import is_trading_day, next_business_day
from _common.labels import (ORCHESTRATION_PLAN_BASIS_CODE,
                            ORCHESTRATION_PLAN_STATE_CODE)
from _common.service_heartbeat import (DAILY_RERUN_WINDOW, daily_due_at,
                                        dependent_prev_task_for, freq_for,
                                        has_own_service_config,
                                        is_resident_for, priority_for)
from _common.sql_views import render_sql_view
from _common.sql_writes import load_sql_write
from .data_definitions import (
    ArrangementInventoryResponse, ArrangementRefreshResponse,
    ArrangementTaskRow,
)
from .orchestration import ORCHESTRATION_DIR, OrchestrationRunner
from .pre_check import DataPreChecker, PreCheckReading

logger = logging.getLogger(__name__)

CHINA_TZ = ZoneInfo("Asia/Shanghai")

_STATE_VIEW = "server_cluster/monitor/orchestration/task_state"
_LAST_SUCCESS_VIEW = "server_cluster/monitor/orchestration/last_success_by_service"
_UPSERT_WRITE = ("server_cluster/monitor/orchestration/"
                 "orchestration_task_state/upsert")

# The ``daily`` skip/postpone window: a daily service stays not_due
# only while its last successful exit is inside this rolling window
# (user-directed 2026-12-11 "update 4hr to 1hr"; 4h from 2026-12-10
# "daily skip/postpone only if last run < 4 hr, not 24 hr"). The
# per-service ``start_time`` rollover it replaced (2026-12-06 —
# downloads 15:30 / later publishers 17:00 / the chain stages 21:00)
# held a daily service until the next day's boundary (~24h). The window
# itself lives in _common.service_heartbeat (DAILY_RERUN_WINDOW — the
# proactive queue driver filters on it too); the TS mirror is
# DAILY_RERUN_WINDOW_MS (data_viz/api/routes/monitor/_shared.ts) — keep
# them in sync.

# Day-step calendar freqs (due again N Shanghai days after the last
# success). ``daily`` is the rolling window below (NOT a calendar
# boundary); month-boundary freqs (monthly / quarterly / semiannually /
# annually) roll to the next calendar period start; ``once`` is
# satisfied by any success; every other freq has no boundary.
_CALENDAR_STEP_DAYS: dict[str, int] = {"weekly": 7}

# The quarterly tasks come due ONE WEEK after the calendar quarter
# start (2027-Jan-01 quarter → due 2027-Jan-08): the downloads that
# ride the quarter boundary get the boundary's data settle first. The
# composition tasks' refresh window (``is_quarter_start`` in
# downloads/_common/monthly.py) matches this delay.
_QUARTER_DUE_DELAY_DAYS = 7

# The freqs whose verdict a calendar boundary decides.
_BOUNDARY_FREQS = frozenset(_CALENDAR_STEP_DAYS) | {
    "daily", "monthly", "quarterly", "semiannually", "annually", "once"}

# How long a second arrangement pass waits for the one in flight
# instead of being refused. A pass is a few queries (seconds — ten
# cold); a refusal is what the nightly chain CANNOT take: it arranges
# each tier right before running it and reads a 409 as "somebody raced
# me to this tier" — with no run to adopt, it aborts the chain. A
# manual pass holding the lock when a tier begins must therefore only
# delay it. Past the wait the refusal stands (a wedged pass).
ARRANGE_WAIT_S = 60.0

# A DOWNLOAD service's name prefix — the daily-freq ones carry the
# non-trading-day rule (see the module docstring, 2026-12-12).
_DOWNLOAD_SERVICE_PREFIX = "downloads."

# The bases whose DUE verdict rests on MISSING-DATA evidence — the
# pre-check found absent sessions (absent from the table, staged, or
# neither). check_failed is fail-open, not evidence of a gap, and the
# gap memory below leaves it alone.
_GAP_BASES = frozenset((
    ORCHESTRATION_PLAN_BASIS_CODE["db_missing"],
    ORCHESTRATION_PLAN_BASIS_CODE["csv_present"],
    ORCHESTRATION_PLAN_BASIS_CODE["csv_missing"]))

# How far a row that is due on missing data is raised above its
# service_config rank (user-directed 2026-12-13 "the maintainer can
# re-prioritize tasks"): the arrangement's ``priority`` is the QUEUE
# order (the board's to-run queue and the task engine's start order),
# so a repair outranks the routine rows of its band — a holed download
# goes before the evening's plain fetches, a holed analysis before the
# night's plain ones. It never reaches the give-way: the runner's
# give-way rank is read off service_config, not off this row. A daily
# non-download at the bonus (70 + 50) still ranks under every plain
# daily download (170) — "daily downloads first" holds.
REPAIR_PRIORITY_BONUS = 50

# The key the per-gap ledger rides under inside ``missing_detail``.
_GAP_KEY = "gap"


class GapLedger(BaseModel):
    """The per-gap memory an arrangement row carries under
    ``missing_detail["gap"]`` (the module docstring — "a due verdict on
    missing data has a memory")."""

    first_arranged: datetime = Field(
        description="When THIS gap (this evidence, hashed) was first "
        "arranged due — a normal exit after it is the clean attempt.")
    signature: str = Field(
        description="The reading's evidence, hashed: a changed reading "
        "is a new gap and starts the memory over.")
    scheduled: bool = Field(
        default=False, description="The gap persisted through a clean "
        "run and nothing upstream repaired its data since: cleared for "
        "the queue until the next scheduled start (the chain passes "
        "still retry it).")

    @staticmethod
    def signature_of(detail: dict) -> str:
        """One gap's identity: the reading's evidence (the absent
        sessions, staged or not, per slice) hashed — the ledger itself
        is left out of it."""
        evidence = {key: value for key, value in detail.items()
                    if key != _GAP_KEY}
        return hashlib.sha1(json.dumps(
            evidence, sort_keys=True, default=str).encode("utf-8")
        ).hexdigest()[:16]

    @classmethod
    def of(cls, detail: dict, previous: "_PreviousRow | None",
           now_cn: datetime) -> "GapLedger":
        """The ledger for the gap ``detail`` describes: the previous
        row's while its signature still matches (the same gap), else a
        new one dated now. Unreadable or absent memory reads as a new
        gap — the fail direction is the old behavior (due)."""
        signature = cls.signature_of(detail)
        prior = ((previous.missing_detail if previous is not None
                  else {}) or {}).get(_GAP_KEY)
        if isinstance(prior, dict):
            try:
                ledger = cls.model_validate(prior)
            except ValidationError:
                ledger = None
            if ledger is not None and ledger.signature == signature:
                return ledger.model_copy(update={"scheduled": False})
        return cls(first_arranged=now_cn, signature=signature)


class _PreviousRow(BaseModel):
    """The row as the LAST arrangement pass wrote it — the gap memory's
    input (one grouped read per pass)."""

    service: str
    missing_detail: dict = Field(default_factory=dict)


class _TierIndex:
    """Tier file → its step services, read on first use and kept for one
    pass (``OrchestrationRunner.plan`` re-reads the file per call)."""

    def __init__(self) -> None:
        self._tiers: dict[str, list[str]] = {}

    def of_tier(self, tier: str) -> list[str]:
        if tier not in self._tiers:
            try:
                self._tiers[tier] = [step.script for step in
                                     OrchestrationRunner.plan(tier).steps]
            except HTTPException:
                self._tiers[tier] = []   # an unreadable tier names nothing
        return self._tiers[tier]

    def all_services(self) -> list[str]:
        return sorted({service
                       for path in ORCHESTRATION_DIR.glob("*.json")
                       for service in self.of_tier(path.stem)})


class _PassContext:
    """What every verdict of one arrangement pass is computed against:
    the audit trail's last successes, the pass's pre-check readings and
    the tier index the dependency rule resolves names through."""

    def __init__(self, successes: dict[str, datetime],
                 readings: dict[str, PreCheckReading] | None = None) -> None:
        self.successes = successes
        self.readings = readings or {}
        self.index = _TierIndex()


def _entry_services(entry: str, index: _TierIndex) -> list[str]:
    """The services one ``dependent_prev_task`` entry names — the task
    graph's resolution rule (maintainer.task_graph): a bare tier name →
    the tier's step services; an exact service name → itself; a dotted
    prefix → the services under it. Residents are left out: a resident
    restarts, it does not "run"."""
    if "." not in entry:
        names = index.of_tier(entry)
    elif has_own_service_config(entry):
        names = [entry]
    else:
        names = [service for service in index.all_services()
                 if service.startswith(entry + ".")]
    return [name for name in names if not is_resident_for(name)]


def _fed_since(service: str, last_success: datetime,
               ctx: _PassContext) -> bool:
    """Has a task ``service`` depends on (its service_config
    ``dependent_prev_task``) REPAIRED its data since ``service``'s own
    last success? A dependency that exited normally after that success
    counts — unless its own reading is still due on MISSING data: it
    ran and its data is still missing, so nothing new flowed down (a
    routine run must not re-arm a dependent's persisting gap every
    evening; a dependency without a reading — the calendar rule, or a
    tier outside this pass — is not judged and counts as before)."""
    for entry in dependent_prev_task_for(service):
        for name in _entry_services(entry, ctx.index):
            at = ctx.successes.get(name)
            if at is None or at <= last_success:
                continue
            reading = ctx.readings.get(name)
            if (reading is not None and reading.state == "due"
                    and ORCHESTRATION_PLAN_BASIS_CODE.get(reading.basis)
                    in _GAP_BASES):
                continue
            return True
    return False


def _trading_day_fail_closed(d: date) -> bool:
    """Is ``d`` an A-share trading day? FAILS CLOSED on an unreadable
    holiday table (the chain gate's own convention —
    ``maintainer.pipeline.trading_day_at``): the daily download a
    broken calendar cannot vouch for stays not_due until the calendar
    reads again."""
    try:
        return is_trading_day(d)
    except Exception:  # noqa: BLE001 — the calendar itself failed
        logger.exception("trading-day check failed — failing closed")
        return False


def _calendar_due_at(freq: str, last_success: datetime,
                     service: str = "") -> datetime:
    """When a boundary freq comes due after ``last_success`` — for
    ``daily`` the next SCHEDULED start
    (:func:`_common.service_heartbeat.daily_due_at`: the service's own
    ``start_time`` boundary after the last success, never earlier than
    the rerun window's end), else midnight Asia/Shanghai of the next
    week / month / quarter / half-year (quarterly: midnight of the 8th
    of the quarter-start month, the one-week delay). Pure calendar
    arithmetic on the LOCAL date/time (the trading calendar's
    timezone). A daily download's boundary never lands on a
    non-trading day: one that would rolls to the next trading day's
    same start_time (nothing is scheduled to fetch there — the
    2026-12-12 weekend rule)."""
    if freq == "daily":
        due = daily_due_at(last_success, service)
        if service.startswith(_DOWNLOAD_SERVICE_PREFIX):
            due = datetime.combine(next_business_day(due.date()),
                                   due.timetz())
        return due
    local = last_success.astimezone(CHINA_TZ)
    d = local.date()
    if freq in _CALENDAR_STEP_DAYS:
        nxt = d + timedelta(days=_CALENDAR_STEP_DAYS[freq])
    elif freq == "monthly":
        nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
    elif freq == "quarterly":
        quarter_month = (d.month - 1) // 3 * 3 + 4  # next quarter's 1st
        if quarter_month > 12:
            nxt = date(d.year + 1, 1, 1)
        else:
            nxt = date(d.year, quarter_month, 1)
        nxt += timedelta(days=_QUARTER_DUE_DELAY_DAYS)
    elif freq == "semiannually":
        nxt = date(d.year + (d.month >= 7), 7 if d.month < 7 else 1, 1)
    elif freq == "annually":
        nxt = date(d.year + 1, 1, 1)
    else:  # pragma: no cover — the verdict never routes other freqs here
        raise ValueError(f"freq {freq!r} has no calendar boundary")
    return datetime.combine(nxt, time.min, tzinfo=CHINA_TZ)


class ArrangementVerdict(BaseModel):
    """One service's verdict, as upserted into its arrangement row —
    the state, the calendar boundary it was computed against, and the
    evidence (the pre-check reading, or the calendar rule)."""

    state: int = Field(description="Label code of orchestration_plan_state.")
    due_at: datetime | None = None
    basis: int = Field(description="Label code of orchestration_plan_basis.")
    missing_count: int = 0
    missing_detail: dict = Field(default_factory=dict)
    repair: bool = Field(
        default=False, description="Due on missing-data evidence — the "
        "row is stored with the repair priority bonus (the queue runs "
        "it first).")
    scheduled: bool = Field(
        default=False, description="A persisting gap: the verdict is its "
        "next scheduled start's (not due before it — for the queue; "
        "the chain passes still retry it), the evidence kept on the "
        "row.")

    @property
    def missing_detail_json(self) -> str | None:
        """The detail as the row's JSONB text (NULL when the calendar
        rule decided — nothing was probed)."""
        return json.dumps(self.missing_detail) if self.missing_detail else None


class ArrangementCounts:
    """One pass's tallies — the refresh summary's atoms."""

    def __init__(self) -> None:
        self.due = 0
        self.not_due = 0
        self.not_due_services: list[str] = []
        self.by_basis: dict[str, int] = {}
        self.check_failed_services: list[str] = []
        self.repaired_services: list[str] = []
        self.scheduled_services: list[str] = []

    def add(self, verdict: ArrangementVerdict, service: str) -> None:
        if verdict.state == ORCHESTRATION_PLAN_STATE_CODE["due"]:
            self.due += 1
        else:
            self.not_due += 1
            self.not_due_services.append(service)
        basis = _BASIS_LABEL[verdict.basis]
        self.by_basis[basis] = self.by_basis.get(basis, 0) + 1
        if basis == "check_failed":
            self.check_failed_services.append(service)
        if verdict.repair:
            self.repaired_services.append(service)
        if verdict.scheduled:
            self.scheduled_services.append(service)


_BASIS_LABEL: dict[int, str] = {
    code: label for label, code in ORCHESTRATION_PLAN_BASIS_CODE.items()}


class OrchestrationArranger:
    """The arrangement writer + inventory face (one instance per server,
    mounted on ``app.state.arrangement``; thread-safe — the router
    resolves the instance off app.state)."""

    def __init__(self) -> None:
        self._arrange_lock = threading.Lock()

    # ------------------------------------------------------------------
    # inventory (GET /arrangement)
    # ------------------------------------------------------------------

    def inventory(self) -> ArrangementInventoryResponse:
        """The current arrangement rows, state and basis decoded through
        the label index (the shared view — the data_viz board reads the
        joined form; this is the monitor area's own raw face)."""
        view = render_sql_view(_STATE_VIEW)
        rows = asyncio.run(self._fetch(view.sql, list(view.params)))
        tasks = [
            ArrangementTaskRow(
                service=str(r["service"]), tier=str(r["tier"]),
                step=str(r["step"]), freq=str(r["freq"]),
                priority=int(r["priority"]),
                state=str(r["state_label"] or "unknown"),
                state_code=int(r["state"]),
                basis=str(r["basis_label"] or "calendar"),
                basis_code=int(r["basis"]),
                missing_count=int(r["missing_count"]),
                missing_detail=_json_or_none(r["missing_detail"]),
                last_success_at=_iso_or_none(r["last_success_at"]),
                due_at=_iso_or_none(r["due_at"]),
                arranged_at=_iso_or_none(r["arranged_at"]))
            for r in rows
        ]
        return ArrangementInventoryResponse(tasks=tasks)

    # ------------------------------------------------------------------
    # arrange (POST /arrangement/refresh; the run path's arrange side)
    # ------------------------------------------------------------------

    def arrange(self, tiers: list[str] | None = None
                ) -> ArrangementRefreshResponse:
        """One arrangement pass: resolve the tier universe, read every
        service's last successful exit and the rows as the last pass
        wrote them in TWO grouped queries, take the declared services'
        data pre-check readings, compute the verdicts (the gap memory
        included), and upsert the rows. ONE pass at a time (a refresh
        racing an arranged tier run would flap the verdicts under the
        runner's feet): a second pass WAITS for the first — the chain's
        per-tier arrange must never be refused (see ARRANGE_WAIT_S)."""
        if not self._arrange_lock.acquire(timeout=ARRANGE_WAIT_S):
            raise HTTPException(
                status_code=409,
                detail="an arrangement pass is already running (waited "
                       f"{ARRANGE_WAIT_S:.0f}s)")
        try:
            tier_files = self._tier_files(tiers)
            universe = self._universe(tier_files)
            successes, previous = asyncio.run(self._fetch_inputs())
            now_cn = datetime.now(CHINA_TZ)
            readings = DataPreChecker.for_services(
                service for service, _tier, _step in universe
                if not is_resident_for(service)).readings(now_cn)
            ctx = _PassContext(successes, readings)
            rows: list[tuple] = []
            counts = ArrangementCounts()
            for service, tier, step in universe:
                if is_resident_for(service):
                    # An always-live service has no "when to run" verdict
                    # (see the module docstring) — no row, never skipped.
                    continue
                freq = freq_for(service)
                verdict = self._verdict(
                    freq, has_own_service_config(service),
                    successes.get(service), now_cn,
                    readings.get(service), service,
                    previous.get(service), ctx)
                priority = priority_for(service)
                if verdict.repair:
                    priority += REPAIR_PRIORITY_BONUS
                rows.append((
                    service, tier, step, freq or "unknown",
                    priority, verdict.state,
                    successes.get(service), verdict.due_at,
                    verdict.basis, verdict.missing_count,
                    verdict.missing_detail_json))
                counts.add(verdict, service)
            if rows:
                asyncio.run(self._write_rows(rows))
            logger.info(
                "arrangement: %d tier(s), %d service(s): %d due (%d on "
                "missing data — repair priority), %d not_due (%d "
                "persisting gap(s) scheduled); pre-check %s",
                len(tier_files), len(rows), counts.due,
                len(counts.repaired_services), counts.not_due,
                len(counts.scheduled_services), counts.by_basis)
            return ArrangementRefreshResponse(
                tiers=len(tier_files), services=len(rows), due=counts.due,
                not_due=counts.not_due,
                not_due_services=counts.not_due_services,
                by_basis=counts.by_basis,
                check_failed_services=counts.check_failed_services,
                repaired_services=counts.repaired_services,
                scheduled_services=counts.scheduled_services)
        finally:
            self._arrange_lock.release()

    # ------------------------------------------------------------------
    # verdict
    # ------------------------------------------------------------------

    def _verdict(self, freq: str | None, own_config: bool,
                 last_success: datetime | None, now_cn: datetime,
                 reading: PreCheckReading | None = None,
                 service: str = "",
                 previous: _PreviousRow | None = None,
                 ctx: _PassContext | None = None
                 ) -> ArrangementVerdict:
        """One service's verdict. A declared pre-check's reading IS the
        verdict (its state and evidence); otherwise — and for ``due_at``
        either way, the board's reference — the boundary rule of the
        module docstring applies (basis ``calendar``). A reading that is
        due on MISSING-DATA evidence then goes through the gap memory
        (:meth:`_remember_gap`)."""
        state, due_at = OrchestrationArranger._calendar_verdict(
            freq, own_config, last_success, now_cn, service)
        if reading is None:
            return ArrangementVerdict(
                state=state, due_at=due_at,
                basis=ORCHESTRATION_PLAN_BASIS_CODE["calendar"])
        verdict = ArrangementVerdict(
            state=ORCHESTRATION_PLAN_STATE_CODE[reading.state],
            due_at=due_at,
            basis=ORCHESTRATION_PLAN_BASIS_CODE[reading.basis],
            missing_count=reading.missing_count,
            missing_detail=dict(reading.missing_detail))
        due = ORCHESTRATION_PLAN_STATE_CODE["due"]
        if verdict.state == due and verdict.basis in _GAP_BASES:
            self._remember_gap(verdict, service, last_success, now_cn,
                               previous, ctx or _PassContext({}))
        return verdict

    @staticmethod
    def _remember_gap(verdict: ArrangementVerdict, service: str,
                      last_success: datetime | None, now_cn: datetime,
                      previous: _PreviousRow | None,
                      ctx: _PassContext) -> None:
        """The gap memory, applied in place to a verdict that is due on
        missing-data evidence (the module docstring). The ledger rides
        under ``missing_detail["gap"]``. The row is SCHEDULED — due
        again only at its ``due_at`` — when the task has already exited
        normally since this same gap was first arranged due and no
        dependency of its has repaired its data since that exit; the
        evidence stays on the row either way. The chain passes read the
        ledger's ``scheduled`` flag and retry the gap regardless."""
        due = ORCHESTRATION_PLAN_STATE_CODE["due"]
        ledger = GapLedger.of(verdict.missing_detail, previous, now_cn)
        if (verdict.due_at is not None and last_success is not None
                and last_success > ledger.first_arranged
                and not _fed_since(service, last_success, ctx)):
            ledger.scheduled = True
            verdict.scheduled = True
            verdict.state = (due if now_cn >= verdict.due_at
                             else ORCHESTRATION_PLAN_STATE_CODE["not_due"])
        verdict.missing_detail[_GAP_KEY] = ledger.model_dump(mode="json")
        # A repair goes to the top of the queue while it IS due — a
        # scheduled gap waiting for its start keeps its plain rank.
        verdict.repair = verdict.state == due

    @staticmethod
    def _calendar_verdict(freq: str | None, own_config: bool,
                          last_success: datetime | None, now_cn: datetime,
                          service: str = ""
                          ) -> tuple[int, datetime | None]:
        """(state code, due_at) under the boundary rule of the module
        docstring. due_at is the boundary the rule keys on (None = no
        boundary: never succeeded / once / a no-window freq /
        unconfigured).

        For ``daily`` the two answers come apart: the STATE is the skip
        rule — not_due only while the last success is younger than
        :data:`DAILY_RERUN_WINDOW` (a chain / backfill pass may re-run a
        daily service before its scheduled start) — while ``due_at`` is
        the SCHEDULED start, the service's own ``start_time`` boundary
        (what the board shows and the proactive driver waits for). A
        daily download on a non-trading day reads not_due either way —
        the pre-check reading (when declared) still overrides."""
        plan_code = ORCHESTRATION_PLAN_STATE_CODE
        if not own_config or freq not in _BOUNDARY_FREQS:
            # Unconfigured or no cadence window (a resident — always
            # lives, no freq — / occasionally / on_demand / unknown): due
            # every pass, the step decides.
            return plan_code["due"], None
        if freq == "once":
            return (plan_code["not_due"] if last_success is not None
                    else plan_code["due"]), None
        if last_success is None:
            return plan_code["due"], None
        due_at = _calendar_due_at(freq, last_success, service)
        if freq == "daily":
            if (service.startswith(_DOWNLOAD_SERVICE_PREFIX)
                    and not _trading_day_fail_closed(now_cn.date())):
                # A daily DOWNLOAD stands down on a non-trading day
                # (weekend / public holiday — user-directed 2026-12-12
                # "let skip weekend and public holiday (unless there is
                # missing date and codes), daily only"): no session
                # publishes then, so its calendar-due run would only
                # re-fetch what the last trading day already fetched.
                # The "unless" is the data pre-check — a DECLARED
                # reading IS the verdict regardless of the day (missing
                # sessions → due: the weekend backfill); only
                # calendar-basis services (no pre-check config) are
                # held here. Non-download daily services and every
                # other freq are untouched.
                return plan_code["not_due"], due_at
            reopen = (last_success.astimezone(CHINA_TZ)
                      + DAILY_RERUN_WINDOW)
            return (plan_code["due"] if now_cn >= reopen
                    else plan_code["not_due"]), due_at
        return (plan_code["due"] if now_cn >= due_at
                else plan_code["not_due"]), due_at

    # ------------------------------------------------------------------
    # universe + persistence
    # ------------------------------------------------------------------

    @staticmethod
    def _tier_files(tiers: list[str] | None) -> list[str]:
        """The tier files to arrange: the requested subset (validated
        through the plan reader) or every file under
        scripts/orchestration/."""
        if tiers is None:
            return sorted(p.stem for p in ORCHESTRATION_DIR.glob("*.json"))
        files: list[str] = []
        for tier in tiers:
            OrchestrationRunner.plan(tier)  # 404/422 for a bad name
            files.append(tier)
        return files

    @staticmethod
    def _universe(tier_files: list[str]
                  ) -> list[tuple[str, str, str]]:
        """(service, tier, step) for every tier file's steps — first
        occurrence per service (a service listed in two tiers arranges
        under the first, same contract as the non-daily tier map)."""
        seen: set[str] = set()
        universe: list[tuple[str, str, str]] = []
        for tier in tier_files:
            try:
                plan = OrchestrationRunner.plan(tier)
            except HTTPException:
                logger.warning("arrangement: tier %s unreadable", tier)
                continue
            for step in plan.steps:
                if step.script in seen:
                    continue
                seen.add(step.script)
                universe.append((step.script, tier, step.num))
        return universe

    @staticmethod
    async def _fetch(sql: str, params: list) -> list:
        conn = await get_db_connection_async()
        try:
            return await conn.fetch(sql, *params)
        finally:
            await conn.close()

    @staticmethod
    async def _fetch_last_success() -> dict[str, datetime]:
        """Every service's last successful exit (one grouped pass over
        the audit trail — never a per-service query loop)."""
        view = render_sql_view(_LAST_SUCCESS_VIEW)
        rows = await OrchestrationArranger._fetch(
            view.sql, list(view.params))
        return {str(r["service"]): r["last_success_at"]
                for r in rows if r["last_success_at"] is not None}

    @staticmethod
    async def _fetch_previous() -> dict[str, _PreviousRow]:
        """The arrangement rows as the last pass wrote them (the whole
        table, one read — the gap memory's input)."""
        view = render_sql_view(_STATE_VIEW)
        rows = await OrchestrationArranger._fetch(
            view.sql, list(view.params))
        return {
            str(r["service"]): _PreviousRow(
                service=str(r["service"]),
                missing_detail=_json_or_none(r["missing_detail"]) or {})
            for r in rows}

    @classmethod
    async def _fetch_inputs(cls) -> tuple[dict[str, datetime],
                                           dict[str, _PreviousRow]]:
        """The pass's two grouped reads: every service's last successful
        exit, and the rows the last pass wrote."""
        successes, previous = await asyncio.gather(
            cls._fetch_last_success(), cls._fetch_previous())
        return successes, previous

    @staticmethod
    async def _write_rows(rows: list[tuple]) -> None:
        """Upsert the arrangement rows (executemany over the action's
        SQL text — the universe is bounded by the tier files, one
        transaction)."""
        sql = load_sql_write(_UPSERT_WRITE)
        conn = await get_db_connection_async()
        try:
            async with conn.transaction():
                await conn.executemany(sql, rows)
        finally:
            await conn.close()


def _iso_or_none(value: object) -> str | None:
    """A DB timestamp → ISO string for the response payload (None-safe)."""
    if isinstance(value, datetime):
        return value.isoformat()
    return None


def _json_or_none(value: object) -> dict | None:
    """A JSONB column → dict for the response payload (asyncpg hands
    JSONB back as text; NULL stays None)."""
    if isinstance(value, str):
        return json.loads(value)
    return value if isinstance(value, dict) else None


router = APIRouter(tags=["arrangement"])


# Sync ``def`` on purpose — the ops classes' asyncio.run faces must run
# on the threadpool (an async def would call asyncio.run from the event
# loop's own thread and raise), same contract as the non-daily routes.
@router.get("/arrangement", response_model=ArrangementInventoryResponse)
def arrangement_inventory(request: Request) -> ArrangementInventoryResponse:
    return request.app.state.arrangement.inventory()


class ArrangementRefreshRequest(BaseModel):
    """The optional body of ``POST /arrangement/refresh``: the tier
    files to arrange. Empty = every tier file (the UI's Arrange now);
    the maintainer's proactive queue driver names its own tier so its
    10-minute check re-reads just those verdicts."""

    tiers: list[str] = Field(default_factory=list)


@router.post("/arrangement/refresh",
             response_model=ArrangementRefreshResponse)
def arrangement_refresh(request: Request,
                        req: ArrangementRefreshRequest | None = None
                        ) -> ArrangementRefreshResponse:
    """One pass over every tier file — the UI's Arrange now action (the
    nightly chain arranges per-tier through /orchestration/run): the
    calendar rule, plus the data pre-check for every service that
    declares one. A body with ``tiers`` narrows the pass to those tier
    files."""
    tiers = (req.tiers if req is not None else None) or None
    return request.app.state.arrangement.arrange(tiers)
