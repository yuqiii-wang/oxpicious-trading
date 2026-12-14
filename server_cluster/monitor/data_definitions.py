"""server_cluster.monitor.data_definitions — the ops surface's typed
payloads (repo convention: pydantic models cross module boundaries)."""
from __future__ import annotations

from pydantic import BaseModel, Field


class HealthCheckItem(BaseModel):
    """One fleet health observation — mirrors
    ``database.monitoring.CheckItem`` (kept local so this package does
    not import the monitoring module at route-definition time)."""

    label: str
    ok: bool
    message: str


class HealthCheckResponse(BaseModel):
    """GET /health-check — the replication + stream-liveness items and
    the same 0/1 exit the CLI maps them to."""

    items: list[HealthCheckItem]
    exit_code: int = Field(description="0 = all ok, 1 = at least one "
                           "alert (the database.monitoring CLI exit).")


class AreaProcess(BaseModel):
    """One resident row of one area server (the shape of the shared
    routers' ResidentStatus — kept loose here so an area's newer fields
    pass through)."""

    service: str
    desired: str | None = None
    state: str | None = None
    pid: int | None = None
    detail: dict = Field(default_factory=dict,
                         description="The source row's remaining fields.")


class AreaFleet(BaseModel):
    """One area server's slice of the fleet."""

    service: str
    area: str
    base_url: str
    reachable: bool
    error: str | None = None
    residents: list[AreaProcess] = Field(default_factory=list)


class AlwaysOnService(BaseModel):
    """One MONITORED_SERVICES always-on entry's heartbeat freshness (the
    cluster servers answer via their area rows; the standalone entries —
    the stream watchdog — only exist as heartbeat rows)."""

    service: str
    beat_age_s: int | None = None
    pid: int | None = None
    stale: bool = Field(description="No row or beat older than "
                        "service_heartbeat.STALE_AFTER_S.")


class FleetResponse(BaseModel):
    """GET /residents — the whole fleet in one view."""

    areas: list[AreaFleet]
    always_on: list[AlwaysOnService]


class EnsureUpAction(BaseModel):
    service: str
    area: str
    action: str = Field(description="started | spawned | already-up")
    ok: bool
    detail: str | None = None


class EnsureUpResponse(BaseModel):
    actions: list[EnsureUpAction]
    brought_up: int = Field(description="How many services were actually "
                            "started/spawned (already-up rows excluded).")


class OrchestrationStep(BaseModel):
    num: str
    script: str
    args: list[str] = Field(default_factory=list)
    src_host: str | None = Field(default=None, description=(
        "Query-destination host group (the per-source schedule): no two "
        "in-flight steps of a run share one, so a step starts as soon "
        "as its host is free; None takes the SERIAL slot — the step runs "
        "alone and nothing runs beside it.")
    )
    can_be_parallel: bool = False
    note: str | None = None
    priority: int = Field(default=0, description=(
        "The step's give-way rank from its service's service_config "
        "entry (downloads domain +100 over the freq rank; higher = "
        "wins conflicts — a strictly lower-priority step holds back / "
        "stops while this one runs)."))
    after: list[str] = Field(default_factory=list, description=(
        "Explicit ordering — the scripts of steps of the SAME tier file "
        "that must exit before this one starts, whatever their exit "
        "code. File position delays nothing: a step without `after` "
        "starts as soon as its host is free."))
    not_before: str | None = Field(default=None, description=(
        "Publish gate 'HH:MM' Asia/Shanghai — the step holds until the "
        "clock passes it. Honored only while the gate is within "
        "ORCHESTRATION_NOT_BEFORE_REACH_S (default 3h) ahead of now: "
        "the nightly fire waits out a gate inside that reach (the "
        "16:00-era fire waited out the 17:00 CSI gate 30-60 min ahead); "
        "a run far from it (the 07:15 back-fill, a midday manual run, "
        "the 21:00 fire long past a 17:00 gate) starts at once."))


class OrchestrationPlan(BaseModel):
    file: str
    steps: list[OrchestrationStep]


class OrchestrationRunRequest(BaseModel):
    file: str = Field(description="The orchestration file name under "
                      "scripts/orchestration/ (e.g. analysis_daily).")
    arrange: bool = Field(default=False, description=(
        "Arrange the tier first (the maintainer's nightly chain passes "
        "true): upsert every step service's verdict into "
        "monitor.orchestration_task_state — its data pre-check where one "
        "is declared (the latest closed sessions absent from its data "
        "table, and whether their source csv is staged), else its "
        "freq-window verdict — and SKIP the not-due steps (state "
        "skipped_not_due) instead of spawning them to internally no-op "
        "off-cadence. The arrangement itself is recorded even with "
        "force — only the skipping is bypassed.")
    )
    force: bool = Field(default=False, description=(
        "Run every step regardless of the arrangement (a manual re-run's "
        "escape hatch — the steps' own incremental guards still apply).")
    )
    only_services: list[str] = Field(default_factory=list, description=(
        "A TASK-level run: start ONLY the steps whose script is in this "
        "list (every step of a named service in the tier file — a "
        "service's steps share one arrangement verdict); the tier file's "
        "other steps are not part of the run at all. Empty = the whole "
        "tier. The maintainer's dependency-driven task driver "
        "(server_cluster/maintainer/task_driver.py) posts one task-run "
        "per ready task this way, so one outstanding task never re-runs "
        "its whole tier. A second run is refused (409) only when it "
        "overlaps a step another in-flight run of the same file holds — "
        "never for the file as a whole.")
    )
    group: str | None = Field(default=None, description=(
        "The drive group this run belongs to (the task driver stamps "
        "one id on every task-run of a pass). Runs of the SAME group "
        "never give way to each other on the priority board's "
        "strictly-higher test — the driver has already ordered them by "
        "dependency and priority (a build's downloads are settled before "
        "it starts) and an unrelated higher-rank task-run of the same "
        "pass must not park or stop it; the same-src rule still holds "
        "across groups and within one. None = an ordinary tier run.")
)


class OrchestrationRunAccepted(BaseModel):
    tag: str
    file: str
    steps: list[OrchestrationStep]


class OrchestrationStepStatus(BaseModel):
    num: str
    script: str
    state: str = Field(description="pending | waiting_priority | running "
                        "| queued_resource | done | failed | skipped_not_due "
                        "(waiting_priority = the step held back while a "
                        "STRICTLY higher-priority run is in flight — the "
                        "service_config priority give-way; it resumes "
                        "when the blocker clears. queued_resource = the "
                        "step's resource pre-check failed (child exit 11 "
                        "VRAM short / 12 RAM short) and it is PARKED for a "
                        "timed retry, not failed: RAM short is tried again "
                        "after the retry delay, a first VRAM-short at once "
                        "after the model-host reclaim; it resolves to done, "
                        "or to failed once its retries are used up. "
                        "skipped_not_due = the arrangement's verdict: the "
                        "service's data is present / its source csv is not "
                        "staged yet (its data pre-check), or its freq window "
                        "holds — the arranged run never spawned it.)")
    tag: str | None = None
    exit_code: int | None = None
    retry_at: float | None = Field(default=None, description=(
        "Epoch seconds of a queued_resource step's next try; null when "
        "the step is not queued."))
    priority: int = Field(default=0, description="The step's give-way "
                          "rank (see OrchestrationStep.priority).")


class OrchestrationRunStatus(BaseModel):
    tag: str
    file: str
    state: str = Field(description="running | done | failed")
    steps: list[OrchestrationStepStatus]


class OrchestrationInFlightRun(BaseModel):
    tag: str
    file: str
    scope: str = Field(default="tier", description=(
        "tier = the whole file's arranged run (the nightly chain's "
        "adopt-or-start contract); tasks = a task-level run restricted "
        "to ``services`` (the dependency-driven task driver's — never a "
        "stand-in for the tier: a client that adopts a run to mean "
        "'the tier ran' must match scope 'tier')."))
    services: list[str] = Field(default_factory=list, description=(
        "The scripts of a task-level run's steps (empty on a whole-tier "
        "run)."))


class OrchestrationInFlightResponse(BaseModel):
    runs: list[OrchestrationInFlightRun] = Field(
        default_factory=list, description="Every tier run currently in "
        "flight (the maintainer's nightly chain adopts these instead of "
        "racing a manual / UI-triggered run).")
    task_runs: bool = Field(
        default=True, description=(
        "This monitor's runner serves TASK-level runs (only_services, "
        "2026-12-13). The maintainer's task driver reads it off this "
        "response BEFORE its first task start: a monitor still on the "
        "pre-task runner ignores only_services and would run a WHOLE "
        "tier per task — its absence means 'not yet restarted onto it'."
        ))


class ArrangementTaskRow(BaseModel):
    """One orchestration-tier service's arrangement row of GET
    /arrangement — the current monitor.orchestration_task_state row,
    state decoded through the label index."""

    service: str
    tier: str
    step: str
    freq: str = Field(description="The step's cadence label (daily | "
                      "weekly | monthly | quarterly | semiannually | "
                      "annually | once; "
                      "'unknown' when unconfigured). Residents "
                      "(is_resident — always live) are not arranged and "
                      "hold no row.")
    priority: int = 0
    state: str = Field(description="unknown | due | not_due (from the "
                       "label domain orchestration_plan_state).")
    state_code: int = 0
    basis: str = Field(default="calendar", description="WHAT the verdict "
                       "rests on (from the label domain "
                       "orchestration_plan_basis): calendar (the freq "
                       "rule — no data pre-check declared) | data_present "
                       "| db_missing | csv_present | csv_missing | "
                       "check_failed (the data pre-check's reading).")
    basis_code: int = 0
    missing_count: int = Field(default=0, description="Sessions the data "
                               "pre-check's verdict turns on — to fetch, "
                               "to load, or absent from the data table "
                               "(0 = none, or the calendar rule decided).")
    missing_detail: dict | None = Field(default=None, description=(
        "The pre-check's session lists — the probed window, the absent "
        "sessions and which of them have their source csv staged (or "
        "the error for check_failed); None under the calendar rule."))
    last_success_at: str | None = None
    due_at: str | None = Field(default=None, description=(
        "The Shanghai-calendar boundary the arrangement keys on (NULL = "
        "no boundary: never succeeded / a resident (always lives, no "
        "freq) / occasionally / on_demand / once).")
    )
    arranged_at: str | None = None


class ArrangementInventoryResponse(BaseModel):
    """GET /arrangement — every arranged service's current verdict."""

    tasks: list[ArrangementTaskRow]


class ArrangementRefreshResponse(BaseModel):
    """POST /arrangement/refresh (and the arrange side of an arranged
    /orchestration/run) — one arrangement pass's summary."""

    tiers: int = Field(description="Tier files arranged.")
    services: int = Field(description="Distinct services arranged.")
    due: int = 0
    not_due: int = 0
    not_due_services: list[str] = Field(
        default_factory=list, description="The not-due services (the "
        "arranged run's skip set).")
    by_basis: dict[str, int] = Field(default_factory=dict,
                                     description="Services per basis label "
                                     "(calendar included) — how many "
                                     "verdicts the data pre-check "
                                     "decided, and what it found.")
    check_failed_services: list[str] = Field(
        default_factory=list, description="Services whose pre-check "
        "probe errored — arranged due fail-open (a caution row each).")
    repaired_services: list[str] = Field(
        default_factory=list, description="Services arranged due on "
        "MISSING-DATA evidence — re-prioritized to the top of the queue "
        "(service_config priority + the arranger's repair bonus).")
    scheduled_services: list[str] = Field(
        default_factory=list, description="Services whose gap persisted "
        "through a clean run — not due again until their next scheduled "
        "start (the due status cleared; the evidence kept on the row).")


class NonDailyTaskRow(BaseModel):
    """One non-daily task of the GET /non-daily inventory — the tier
    step (orchestration), its check config (non_daily_checks tree), and
    its current state row (monitor.non_daily_task_state) merged."""

    service: str
    tier: str
    step: str
    script: str
    args: list[str] = Field(default_factory=list)
    check: str | None = Field(default=None, description="The configured "
                             "check kind; None = schedule-only monitoring.")
    rerun_args: list[str] = Field(default_factory=list)
    rerun_eligible: bool = Field(description="Whether the weekend "
                                 "backfill may re-run this task.")
    state: str = Field(default="unknown", description="unknown | "
                       "complete | missing | check_failed (from the "
                       "label domain non_daily_state).")
    state_code: int = 0
    missing_count: int = 0
    missing_detail: dict | None = None
    attempts: int = 0
    last_check_at: str | None = None
    last_rerun_at: str | None = None
    next_check_at: str | None = None
    run_state: int = Field(default=0, description="The chunked-run "
           "header (label domain non_daily_run_state): 0 idle | 1 "
           "running | 2 interrupted | 3 done | 4 failed.")
    run_state_label: str | None = Field(default=None, description="idle | "
           "running | interrupted | done | failed; NULL = never ran "
           "through the chunk-progress engine.")
    run_started_at: str | None = None
    run_updated_at: str | None = None
    chunk_kind: str | None = Field(default=None, description="code | "
           "month | file | source | run — what a chunk key is.")
    chunks_total: int = 0
    chunks_done: int = 0
    chunks_running: int = 0
    chunks_failed: int = 0
    chunks_pending: int = 0
    # the ledger's data-unit level (2026-12-06): one report period per
    # code for the report crawls — the fine grain of "what is done,
    # what remains"
    units_total: int = 0
    units_done: int = 0
    units_running: int = 0
    units_failed: int = 0
    units_pending: int = 0
    ledger_finished: bool | None = Field(
        default=None,
        description='"Is it all finished?" — every ledger row (chunks '
                    'and units) done. None = the task never ran through '
                    'the chunk engine (no rows).')
    remaining_chunks: list[str] = Field(
        default_factory=list,
        description="The not-done top-level chunks (failed first, then "
                    "the running one, then pending), capped — what "
                    "remains at the resume grain.")
    remaining_units: list[str] = Field(
        default_factory=list,
        description="The not-done data units ('<parent>/<unit>'), "
                    "failed first, capped.")


class NonDailyInventoryResponse(BaseModel):
    """GET /non-daily — every non-daily tier's tasks with their check
    configs and current completeness state."""

    tasks: list[NonDailyTaskRow]


class NonDailyReapResponse(BaseModel):
    """POST /non-daily/reap — the dead-run reaper alone (a progress
    reader's pre-read): the chunk rows it set back to pending."""

    reaped_chunks: int = Field(
        0, description="running chunk rows of dead children set back to "
                       "pending by this pass (0 = every running run has "
                       "a live child).")


class NonDailyEvaluateResponse(BaseModel):
    """POST /non-daily/evaluate — one check pass over the configured
    tasks; the per-task verdicts land in monitor.non_daily_task_state."""

    evaluated: int
    complete: int
    missing: int
    check_failed: int


class NonDailyBackfillRequest(BaseModel):
    """POST /non-daily/backfill — the weekend re-run drive's body."""

    dry_run: bool = Field(default=False, description="Report the due "
                          "re-runs without submitting them.")


class NonDailyBackfillRerun(BaseModel):
    """One task the backfill drove (or, on dry_run, would drive)."""

    service: str
    tier: str
    module: str
    args: list[str] = Field(default_factory=list)
    dry_run: bool = False
    submitted: bool = False
    exit_code: int | None = None
    yields: int = Field(default=0, description="Times the re-run was "
                        "stopped mid-flight to give way to a strictly "
                        "higher-priority orchestration run (each stop "
                        "waits the blocker out, then resumes the task "
                        "as a fresh child).")
    state_after: str | None = Field(default=None, description="The "
                                    "post-rerun re-check verdict.")
    resumed: bool = Field(default=False, description="The spawn picked "
           "up an interrupted run (its chunk ledger keeps the done "
           "items).")
    chunks_done_at_drive: int = Field(default=0, description="Done "
           "chunks the ledger already held when the drive submitted "
           "the run — the resume's starting credit.")


class NonDailyBackfillResponse(BaseModel):
    """POST /non-daily/backfill — the drive's summary."""

    evaluated: int
    missing: int
    due: list[str] = Field(default_factory=list)
    reruns: list[NonDailyBackfillRerun] = Field(default_factory=list)
    detail: str = ""


class WorkloadThresholds(BaseModel):
    """The watch's knobs (the monitor area's AreaConfig values, echoed
    so a status reader can interpret the streaks without the config)."""

    cpu_cores: float = Field(description="A sample is CPU-high at this "
                             "many busy cores (machine-wide cpu_pct / "
                             "core count).")
    gpu_util_pct: float = Field(description="A sample is GPU-high at "
                                "this device utilization while the pid "
                                "holds GPU memory.")
    sustain_s: float = Field(description="The continuous-high streak "
                             "that fires the maintainer recycle.")
    scan_s: float = Field(description="The detector pass cadence.")
    cooldown_s: float = Field(description="Minimum time between two "
                              "recycle requests for the same service.")


class WorkloadRow(BaseModel):
    """ONE (service, pid) life's continuous-high state at the last scan
    — the streak clock the user rule describes: it grows while every
    sample stays high, and ANY sample below a threshold resets it to
    zero (the recycle fires only while the streak is still alive)."""

    service: str
    pid: int | None = None
    high_now: bool = Field(default=False,
                           description="The newest sample is high.")
    kind: str | None = Field(default=None,
                             description="cpu | gpu | cpu+gpu | None — "
                             "which signals are high at the newest "
                             "sample.")
    streak_s: float = Field(default=0.0,
                            description="The current continuous-high "
                            "streak (0 when not high now).")
    cores_now: float | None = Field(default=None,
                                    description="The newest sample's "
                                    "busy cores (cpu_pct × core count).")
    gpu_util_now: float | None = Field(default=None,
                                       description="The device "
                                       "utilization at the newest "
                                       "sample (host attribution).")
    samples: int = Field(default=0, description="Audit rows in the "
                         "scan window for this life.")
    last_fired_at: str | None = Field(default=None,
                                      description="When the recycle "
                                      "last fired for this service "
                                      "(any pid).")
    cooldown_left_s: float | None = Field(default=None,
                                          description="Seconds until "
                                          "the service may fire again.")
    recycle_state: str | None = Field(default=None,
                                      description="The last pass's "
                                      "action note (requested / "
                                      "deferred / ineligible / ...).")


class WorkloadStatus(BaseModel):
    """GET /workload + POST /workload/scan — the watch's whole view."""

    scanned_at: str
    thresholds: WorkloadThresholds
    rows: list[WorkloadRow] = Field(default_factory=list)
    fired_recent: list[str] = Field(default_factory=list,
                                    description="Services the watch "
                                    "fired a recycle for inside the "
                                    "cooldown window.")
