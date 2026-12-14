/**
 * Monitor-area client — THE typed HTTP client for the server cluster's
 * ops surface (server_cluster/monitor, FastAPI on 127.0.0.1:8773).
 *
 * Every monitor-route handler proxies to these JSON endpoints instead of
 * spawning local WSL commands (the 2026-11 hard cut): the fleet health
 * check (the former `python -m database.monitoring` spawn), resident
 * aggregation + ensure-up (the former keeper session + pgrep pass), and
 * the orchestration tier runner (the former run_steps.sh sh spawn,
 * retired with the rest of the sh tier).
 */

import { HttpError } from "../../lib/http.js";

const MONITOR_BASE = "http://127.0.0.1:8773";

/** One fetch with an abort timeout; throws HttpError(502, UPSTREAM_FAILED)
 *  on ANY upstream failure (network, non-OK status, timeout) so routes
 *  surface HTTP 502 instead of an opaque 500 TypeError. */
async function monitorFetch<T>(
  path: string,
  init: RequestInit,
  timeoutMs: number,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${MONITOR_BASE}${path}`, {
      ...init,
      signal: controller.signal,
    });
    if (!res.ok) {
      let detail = `${res.status}`;
      try {
        const body = (await res.json()) as { detail?: string };
        if (body?.detail) detail = body.detail;
      } catch {
        // non-JSON error body — the status line is the message
      }
      throw new HttpError(502, "UPSTREAM_FAILED", `monitor ${path} → ${detail}`);
    }
    return (await res.json()) as T;
  } catch (err) {
    if (err instanceof HttpError) throw err;
    if (err instanceof Error && err.name === "AbortError") {
      throw new HttpError(
        502,
        "UPSTREAM_FAILED",
        `monitor ${path} timed out after ${timeoutMs}ms`,
      );
    }
    const causeCode = (err as { cause?: { code?: string } } | null)?.cause?.code;
    const msg = err instanceof Error ? err.message : String(err);
    const suffix = causeCode ? ` (${causeCode})` : "";
    throw new HttpError(
      502,
      "UPSTREAM_FAILED",
      `monitor ${path} unreachable: ${msg}${suffix}`,
    );
  } finally {
    clearTimeout(timer);
  }
}

// ---------------------------------------------------------------------------
//  payloads (mirrors server_cluster/monitor/data_definitions.py)
// ---------------------------------------------------------------------------

export interface MonitorHealthItem {
  label: string;
  ok: boolean;
  message: string;
}

export interface MonitorHealthCheck {
  items: MonitorHealthItem[];
  exit_code: number;
}

export interface MonitorAreaProcess {
  service: string;
  desired?: string | null;
  state?: string | null;
  pid?: number | null;
  detail?: MonitorProcessDetail | Record<string, unknown>;
}

/** The unified detail payload ONE resident row folds (server_cluster/
 *  _common/routers/process_detail.py ProcessDetail — the 2026-11-21
 *  control unification plan Phase 3): supervisor row + heartbeat
 *  evidence (incl. the child-REPORTED progress columns — smallint
 *  label codes; decode at this boundary via label-codes) + the DERIVED
 *  progress (the missing-set oracle from the data tables) + the
 *  service_config control summary + the log tail. */
export interface MonitorProcessDetailHeartbeat {
  service: string;
  pid?: number | null;
  started_at?: string | null;
  beat_age_s?: number | null;
  scope?: string | null;
  sub_scope?: string | null;
  stop_reason?: string | null;
  is_normal_exit?: boolean | null;
  stopped_at?: string | null;
  live_parallel?: number | null;
  max_parallel?: number | null;
  code_fingerprint?: string | null;
  fingerprint_stale?: boolean | null;
  progress_phase?: number | null;
  progress_state?: number | null;
  progress_payload?: Record<string, unknown> | null;
  progress_at?: string | null;
  progress_age_s?: number | null;
}

export interface MonitorProcessDerivedAsset {
  name?: string;
  identity_table?: string;
  intraday_table?: string;
  code_column?: string;
  exchange_column?: string | null;
  exchange?: string | null;
  progress?: {
    trade_date?: string | null;
    n_identity?: number;
    n_total_codes?: number;
    max_time?: string | null;
    n_codes_done?: number;
    close_reached?: boolean;
  };
}

export interface MonitorProcessDetail {
  service: string;
  area?: string;
  resident?: {
    service: string;
    desired: string;
    state: string;
    pid: number | null;
    adopted?: boolean;
    restarts_recent?: number;
    backoff_until?: number | null;
  } | null;
  heartbeat?: MonitorProcessDetailHeartbeat | null;
  derived_progress?: {
    kind: string;
    detail: Record<string, unknown>;
  } | null;
  config?: {
    resource_class?: string;
    pausable?: boolean;
    max_pause_s?: number;
    max_parallel?: number;
    priority?: number;
    is_resident?: boolean;
  };
  log_tail?: string;
}

export interface MonitorAreaFleet {
  service: string;
  area: string;
  base_url: string;
  reachable: boolean;
  error: string | null;
  residents: MonitorAreaProcess[];
}

export interface MonitorAlwaysOnService {
  service: string;
  beat_age_s: number | null;
  pid: number | null;
  stale: boolean;
}

export interface MonitorFleet {
  areas: MonitorAreaFleet[];
  always_on: MonitorAlwaysOnService[];
}

export interface MonitorEnsureUpAction {
  service: string;
  area: string;
  action: string;
  ok: boolean;
  detail: string | null;
}

export interface MonitorEnsureUp {
  actions: MonitorEnsureUpAction[];
  brought_up: number;
}

export interface MonitorOrchestrationStep {
  num: string;
  script: string;
  args: string[];
  src_host: string | null;
  can_be_parallel: boolean;
  note: string | null;
}

export interface MonitorOrchestrationRun {
  tag: string;
  file: string;
  steps: MonitorOrchestrationStep[];
}

export interface MonitorOrchestrationStepStatus {
  num: string;
  script: string;
  /** waiting_priority = held back while a strictly higher-priority run
   *  is in flight (the service_config priority give-way);
   *  queued_resource = the step's resource pre-check failed (child exit
   *  11 VRAM short / 12 RAM short) and it is parked for a timed retry
   *  (RAM after the retry delay, a first VRAM short at once after the
   *  model-host reclaim) — not failed until its retries are used up;
   *  skipped_not_due = the arrangement's verdict (the freq window
   *  holds — the arranged run never spawned the step). */
  state:
    | "pending"
    | "waiting_priority"
    | "running"
    | "queued_resource"
    | "done"
    | "failed"
    | "skipped_not_due";
  tag: string | null;
  exit_code: number | null;
  /** Epoch seconds of a queued_resource step's next try; null unless queued. */
  retry_at: number | null;
  priority: number;
}

export interface MonitorOrchestrationStatus {
  tag: string;
  file: string;
  state: "running" | "done" | "failed";
  steps: MonitorOrchestrationStepStatus[];
}

// Non-daily tasks (server_cluster/monitor/non_daily.py — mirrors of the
// data_definitions.py payload models)

export interface MonitorNonDailyTask {
  service: string;
  tier: string;
  step: string;
  script: string;
  args: string[];
  check: string | null;
  rerun_args: string[];
  rerun_eligible: boolean;
  state: "unknown" | "complete" | "missing" | "check_failed";
  state_code: number;
  missing_count: number;
  missing_detail: Record<string, unknown> | null;
  attempts: number;
  last_check_at: string | null;
  last_rerun_at: string | null;
  next_check_at: string | null;
  /** The chunked-run header (2026-12-05 chunk-progress engine) + the
   *  monitor.non_daily_progress ledger aggregate (nulls / 0 when the
   *  task never ran through the engine). */
  run_state: number;
  run_state_label: string | null;
  run_started_at: string | null;
  run_updated_at: string | null;
  chunk_kind: string | null;
  chunks_total: number;
  chunks_done: number;
  chunks_running: number;
  chunks_failed: number;
  chunks_pending: number;
  /** The ledger's data-unit level (2026-12-06): one report period per
   *  code for the report crawls; ledger_finished answers "is it all
   *  finished?" (null = never ran through the engine), the remaining
   *  lists are the capped not-done samples, failed first. */
  units_total: number;
  units_done: number;
  units_running: number;
  units_failed: number;
  units_pending: number;
  ledger_finished: boolean | null;
  remaining_chunks: string[];
  remaining_units: string[];
}

export interface MonitorNonDailyInventory {
  tasks: MonitorNonDailyTask[];
}

/** POST /non-daily/reap — the dead-run reaper's tally (the chunk rows
 *  it set back to pending; 0 = every running run has a live child). */
export interface MonitorNonDailyReap {
  reaped_chunks: number;
}

export interface MonitorNonDailyEvaluate {
  evaluated: number;
  complete: number;
  missing: number;
  check_failed: number;
}

export interface MonitorNonDailyRerun {
  service: string;
  tier: string;
  module: string;
  args: string[];
  dry_run: boolean;
  submitted: boolean;
  exit_code: number | null;
  state_after: string | null;
  /** The spawn picked up an interrupted run (its chunk ledger keeps
   *  the done items); chunks_done_at_drive = the done credit it starts
   *  from. An in-flight repair is NOT re-driven (submitted false). */
  resumed: boolean;
  chunks_done_at_drive: number;
}

export interface MonitorNonDailyBackfill {
  evaluated: number;
  missing: number;
  due: string[];
  reruns: MonitorNonDailyRerun[];
  detail: string;
}

// Orchestration arrangement (server_cluster/monitor/arrangement.py —
// mirrors of the data_definitions.py payload models)

export interface MonitorArrangementTask {
  service: string;
  tier: string;
  step: string;
  freq: string;
  priority: number;
  state: "unknown" | "due" | "not_due";
  state_code: number;
  /** WHAT the verdict rests on: calendar (the freq rule) or the data
   *  pre-check's reading (server_cluster/monitor/pre_check.py). */
  basis: string;
  basis_code: number;
  missing_count: number;
  missing_detail: Record<string, unknown> | null;
  last_success_at: string | null;
  due_at: string | null;
  arranged_at: string | null;
}

export interface MonitorArrangementInventory {
  tasks: MonitorArrangementTask[];
}

export interface MonitorArrangementRefresh {
  tiers: number;
  services: number;
  due: number;
  not_due: number;
  not_due_services: string[];
  /** Services per basis label (calendar included) — how many verdicts
   *  the data pre-check decided, and what it found. */
  by_basis: Record<string, number>;
  /** Services whose pre-check probe errored — arranged due fail-open. */
  check_failed_services: string[];
  /** Due on MISSING data — stored at repair priority (the service_config
   *  rank + the arranger's bonus: the queue runs them first). Absent on
   *  a monitor still on the arranger before 2026-12-13. */
  repaired_services?: string[];
  /** Gaps that persisted through a clean run — not due again before the
   *  next scheduled start (the due status cleared). */
  scheduled_services?: string[];
}

// ---------------------------------------------------------------------------
//  API
// ---------------------------------------------------------------------------

const TIMEOUT_MS = 10_000;
const RUN_TIMEOUT_MS = 15_000;

/** GET /health-check — the fleet health items (replication + stream
 *  liveness) with the CLI-equivalent 0/1 exit. */
export function monitorHealthCheck(): Promise<MonitorHealthCheck> {
  return monitorFetch<MonitorHealthCheck>(
    "/health-check", { method: "GET" }, TIMEOUT_MS,
  );
}

/** GET /residents — the whole fleet: every area's resident rows plus
 *  the always-on services' heartbeat freshness. */
export function monitorResidents(): Promise<MonitorFleet> {
  return monitorFetch<MonitorFleet>(
    "/residents", { method: "GET" }, TIMEOUT_MS,
  );
}

/** POST /residents/ensure-up — start every desired-running-but-down
 *  resident (and spawn a stale stream watchdog). Idempotent. */
export function monitorEnsureUp(): Promise<MonitorEnsureUp> {
  return monitorFetch<MonitorEnsureUp>(
    "/residents/ensure-up", { method: "POST" }, TIMEOUT_MS,
  );
}

/** POST /orchestration/run — start ONE orchestration tier run (the
 *  monitor area executes the steps serially). */
export function monitorRunOrchestration(
  file: string,
): Promise<MonitorOrchestrationRun> {
  return monitorFetch<MonitorOrchestrationRun>(
    "/orchestration/run",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file }),
    },
    RUN_TIMEOUT_MS,
  );
}

/** GET /orchestration/run/{tag} — one tier run's step statuses. */
export function monitorOrchestrationStatus(
  tag: string,
): Promise<MonitorOrchestrationStatus> {
  return monitorFetch<MonitorOrchestrationStatus>(
    `/orchestration/run/${encodeURIComponent(tag)}`,
    { method: "GET" }, TIMEOUT_MS,
  );
}

/** GET /orchestration — the tier file names the monitor area serves. */
export function monitorOrchestrationFiles(): Promise<string[]> {
  return monitorFetch<string[]>("/orchestration", { method: "GET" },
    TIMEOUT_MS);
}

/** GET /orchestration/{file} — one tier's step plan (the dry-run echo). */
export function monitorOrchestrationPlan(
  file: string,
): Promise<{ file: string; steps: MonitorOrchestrationStep[] }> {
  return monitorFetch(
    `/orchestration/${encodeURIComponent(file)}`, { method: "GET" },
    TIMEOUT_MS,
  );
}

// ---------------------------------------------------------------------------
//  Orchestration arrangement (the freq-window run / don't-run face)
// ---------------------------------------------------------------------------

/** One arrangement pass is a grouped read + bounded upsert batch over
 *  the tier universe — generous but not open-ended. */
const ARRANGEMENT_REFRESH_TIMEOUT_MS = 120_000;

/** POST /arrangement/refresh — one pass over every orchestration tier
 *  file: upsert each service's verdict into
 *  monitor.orchestration_task_state (what the nightly chain's per-tier
 *  arrange side does; the UI's Arrange now action) — the freq-window
 *  rule, or the service's data pre-check where one is declared (one
 *  session-presence query per distinct table slice: well under a second
 *  for one tier, a few seconds — ten cold — over every tier). */
export function monitorArrangementRefresh(): Promise<MonitorArrangementRefresh> {
  return monitorFetch<MonitorArrangementRefresh>(
    "/arrangement/refresh",
    { method: "POST" },
    ARRANGEMENT_REFRESH_TIMEOUT_MS,
  );
}

/** Whether the monitor has restarted onto the 2026-12-13 runner AND
 *  arranger — read off the in-flight face's ``task_runs`` flag (absent
 *  on a monitor still on the code before that date). Both changed in
 *  one restart, so the flag vouches for the arranger's GAP MEMORY too:
 *  there a row that ran clean against a persisting gap is scheduled,
 *  not re-armed by the next arrangement pass — which is what makes a
 *  manual "Arrange now" safe while a chain pass runs. An unreachable
 *  monitor reads false. */
export async function monitorOnTaskRunner(): Promise<boolean> {
  try {
    const body = await monitorFetch<{ task_runs?: boolean }>(
      "/orchestration/in-flight",
      { method: "GET" },
      TIMEOUT_MS,
    );
    return body.task_runs === true;
  } catch {
    return false;
  }
}

// The maintainer area (server_cluster/maintainer, 8775) — the cluster's
// ONE chain driver: every nightly-chain pass runs under its lock.
const MAINTAINER_BASE = "http://127.0.0.1:8775";

/** Whether a nightly chain pass is executing right now — the
 *  maintainer's GET /pipeline/last-pass (``running`` = its chain lock).
 *  An unreachable maintainer means no chain can be running (it drives
 *  every one), so that reads false rather than failing the caller. */
export async function monitorPipelineRunning(): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 5_000);
  try {
    const res = await fetch(`${MAINTAINER_BASE}/pipeline/last-pass`, {
      signal: controller.signal,
    });
    if (!res.ok) return false;
    const body = (await res.json()) as { running?: boolean };
    return body.running === true;
  } catch {
    return false;
  } finally {
    clearTimeout(timer);
  }
}

// ---------------------------------------------------------------------------
//  Non-daily tasks (the completeness checks + weekend backfill face)
// ---------------------------------------------------------------------------

/** A check pass / backfill drive can take a while (one SQL check per
 *  task; the drive re-runs modules) — generous bounds. */
const NON_DAILY_EVALUATE_TIMEOUT_MS = 120_000;
const NON_DAILY_BACKFILL_TIMEOUT_MS = 3_600_000;

/** GET /non-daily — every non-daily tier's tasks with their check
 *  configs and current completeness state. */
export function monitorNonDailyInventory(): Promise<MonitorNonDailyInventory> {
  return monitorFetch<MonitorNonDailyInventory>(
    "/non-daily", { method: "GET" }, TIMEOUT_MS,
  );
}

/** POST /non-daily/reap — the dead-run reaper alone (two small
 *  set-based statements): a chunked run still marked running whose
 *  child is gone is set interrupted. A progress reader asks for it
 *  right before it reads its ledger view. */
export function monitorNonDailyReap(): Promise<MonitorNonDailyReap> {
  return monitorFetch<MonitorNonDailyReap>(
    "/non-daily/reap", { method: "POST" }, TIMEOUT_MS,
  );
}

/** POST /non-daily/evaluate — one check pass; the per-task verdicts
 *  land in monitor.non_daily_task_state. */
export function monitorNonDailyEvaluate(): Promise<MonitorNonDailyEvaluate> {
  return monitorFetch<MonitorNonDailyEvaluate>(
    "/non-daily/evaluate", { method: "POST" }, NON_DAILY_EVALUATE_TIMEOUT_MS,
  );
}

/** POST /non-daily/backfill — the weekend drive: evaluate, re-run each
 *  due missing task, re-check, schedule the weekly retry. */
export function monitorNonDailyBackfill(
  dryRun: boolean,
): Promise<MonitorNonDailyBackfill> {
  return monitorFetch<MonitorNonDailyBackfill>(
    "/non-daily/backfill",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ dry_run: dryRun }),
    },
    NON_DAILY_BACKFILL_TIMEOUT_MS,
  );
}

// ---------------------------------------------------------------------------
//  Workload watch (2026-12-08) — the continuous high-workload streaks
// ---------------------------------------------------------------------------

export interface MonitorWorkloadThresholds {
  cpu_cores: number;
  gpu_util_pct: number;
  sustain_s: number;
  scan_s: number;
  cooldown_s: number;
}

export interface MonitorWorkloadRow {
  service: string;
  pid: number | null;
  high_now: boolean;
  kind: string | null;
  streak_s: number;
  cores_now: number | null;
  gpu_util_now: number | null;
  samples: number;
  last_fired_at: string | null;
  cooldown_left_s: number | null;
  recycle_state: string | null;
}

export interface MonitorWorkloadStatus {
  scanned_at: string;
  thresholds: MonitorWorkloadThresholds;
  rows: MonitorWorkloadRow[];
  fired_recent: string[];
}

/** GET /workload — the last detector pass's streak table (every
 *  monitored life's continuous-high clock + the thresholds). */
export function monitorWorkload(): Promise<MonitorWorkloadStatus> {
  return monitorFetch<MonitorWorkloadStatus>(
    "/workload", { method: "GET" }, TIMEOUT_MS,
  );
}

/** POST /workload/scan — one detector pass NOW (firing included): the
 *  streaks recompute from the resource audit and the ripe ones alert +
 *  recycle through the maintainer. */
export function monitorWorkloadScan(): Promise<MonitorWorkloadStatus> {
  return monitorFetch<MonitorWorkloadStatus>(
    "/workload/scan", { method: "POST" }, TIMEOUT_MS,
  );
}

/** One fetch against the maintainer's action face (8775) with the
 *  monitorFetch error contract; the recycle pass-through's helper. */
async function maintainerFetch<T>(
  path: string,
  init: RequestInit,
  timeoutMs: number,
): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${MAINTAINER_BASE}${path}`, {
      ...init,
      signal: controller.signal,
    });
    if (!res.ok) {
      let detail = `${res.status}`;
      try {
        const body = (await res.json()) as { detail?: string };
        if (body?.detail) detail = body.detail;
      } catch {
        // non-JSON error body — the status line is the message
      }
      throw new HttpError(502, "UPSTREAM_FAILED",
        `maintainer ${path} → ${detail}`);
    }
    return (await res.json()) as T;
  } catch (err) {
    if (err instanceof HttpError) throw err;
    if (err instanceof Error && err.name === "AbortError") {
      throw new HttpError(502, "UPSTREAM_FAILED",
        `maintainer ${path} timed out after ${timeoutMs}ms`);
    }
    const msg = err instanceof Error ? err.message : String(err);
    throw new HttpError(502, "UPSTREAM_FAILED",
      `maintainer ${path} unreachable: ${msg}`);
  } finally {
    clearTimeout(timer);
  }
}

export interface MaintainerRecycleResponse {
  service: string;
  ok: boolean;
  action: string;
  killed_pid: number | null;
  restart_due_s: number | null;
  restart_at: string | null;
  detail: string | null;
}

/** POST /processes/{service}/recycle on the maintainer — the
 *  high-workload recycle face (kill → two minutes → restart). The kill
 *  leg runs IN the request (the scope server's stop grace bounds it);
 *  the restart leg is scheduled there. */
export function maintainerRecycle(
  service: string,
  body: { reason?: string; source?: string; pid?: number } = {},
): Promise<MaintainerRecycleResponse> {
  return maintainerFetch<MaintainerRecycleResponse>(
    `/processes/${encodeURIComponent(service)}/recycle`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
    45_000,
  );
}

// ---------------------------------------------------------------------------
//  Maintainer schedule, progress, last-run & queue (8775 GET /jobs)
// ---------------------------------------------------------------------------

export interface MaintainerLastPassSummary {
  started_at: string | null;
  ended_at: string | null;
  ok: boolean | null;
  exit_reason: string | null;
  last_ok_started_at: string | null;
}

export interface MaintainerJobResult {
  job: string;
  started_at: string;
  duration_s: number;
  ok: boolean;
  detail: string;
  deleted: string[];
}

export interface MaintainerQueuedJobEntry {
  job: string;
  lane: string;
  priority: number;
  fire_at: string;
  due_fire: string;
  reason: string;
  enqueued_at: string;
  state: "queued" | "held" | "running";
  hold_reason: string | null;
}

export interface MaintainerJobScheduleStatus {
  name: string;
  description: string;
  scheduled: boolean;
  fire_at: string | null;
  lane: string;
  priority: number;
  state: "idle" | "queued" | "held" | "running";
  running_since: string | null;
  hold_reason: string | null;
  queued_for_fire: string | null;
  queued_reason: string | null;
  last_due_fire: string | null;
  past_due: boolean;
  next_fire_at: string | null;
  last_run: MaintainerLastPassSummary | null;
  last_result: MaintainerJobResult | null;
}

export interface MaintainerQueueSnapshot {
  checked_at: string;
  running: MaintainerQueuedJobEntry[];
  queued: MaintainerQueuedJobEntry[];
  held: MaintainerQueuedJobEntry[];
  past_due_count: number;
}

export interface MaintainerJobsResponse {
  jobs: MaintainerJobScheduleStatus[];
  queue: MaintainerQueueSnapshot;
}

/** GET /jobs on the maintainer — every scheduled job's DB-backed last
 *  run, live progress state, past-due verdict, next fire time, and the
 *  live queue snapshot. */
export function maintainerJobs(): Promise<MaintainerJobsResponse> {
  return maintainerFetch<MaintainerJobsResponse>(
    "/jobs",
    { method: "GET" },
    15_000,
  );
}

/** One stage-completeness item's verdict (the maintainer's
 *  StageGapOutcome): a gap-row view read — missing DATES (the expected
 *  session wholly absent) + missing CODES (under the 0.9 partial-load
 *  ratio, or a per-code frontier lag past the 1-day stagger slack). */
export interface MaintainerStageGapOutcome {
  item: string;
  stage: string;
  tier: string;
  state: "complete" | "gaps" | "check_failed";
  missing_dates: number;
  missing_codes: number;
  sample: Array<{ date: string | null; code: string | null; detail: string | null }>;
  notes: string | null;
}

/** The stage data-completeness reading (the nightly chain's run-order
 *  face): the maintainer's GET /stage-completeness serves the last
 *  reading its stage gates' data phase / daily check / a manual check
 *  persisted; POST /stage-completeness/check re-reads live first. */
export interface MaintainerStageCompleteness {
  present: boolean;
  checked_at: string | null;
  total_gap_items: number;
  outcomes: MaintainerStageGapOutcome[];
}

/** GET /stage-completeness on the maintainer — the persisted reading
 *  (instant; a state-file read). */
export function maintainerStageCompleteness(): Promise<MaintainerStageCompleteness> {
  return maintainerFetch<MaintainerStageCompleteness>(
    "/stage-completeness",
    { method: "GET" },
    15_000,
  );
}

/** One task of the maintainer's TASK PLAN (GET /task-plan — the nightly
 *  task engine's live, read-only evaluation of its dependency graph,
 *  2026-12-13): what the next drive would start and what waits on what. */
export interface MaintainerTaskPlanRow {
  service: string;
  tier: string;
  steps: string[];
  /** 0 daily download | 1 other daily / pass tier | 2 never started. */
  band: number;
  /** The queue priority the driver starts by: the arrangement row's
   *  stored one (service_config rank + the repair bonus while the row is
   *  due on missing data). */
  priority: number;
  /** The service_config dependent_prev_task entries, as written. */
  dependent_prev_task: string[];
  /** Every dependency the graph resolved for this task — the entries
   *  plus the tier `after` ordering, resolved into service names (the
   *  board's dependency-chain face). Absent on an older maintainer. */
  depends_on?: string[];
  /** The arrangement row's next scheduled start (null = no boundary).
   *  Absent on an older maintainer. */
  due_at?: string | null;
  /** The verdict rests on missing-data evidence — a repair row (it is
   *  stored at repair priority and runs first). Absent on a maintainer
   *  still on the plan before 2026-12-13. */
  missing_data?: boolean;
  /** running | ready | waiting | not_due | resident | not_daily */
  state: string;
  /** The dependencies whose data is not loaded yet. */
  waiting_on: string[];
  reason: string;
}

export interface MaintainerTaskPlan {
  tiers: string[];
  /** Whose readiness rule the rows answer to: chain (the nightly
   *  drain, the default) or queue (the proactive to-run queue's own). */
  face?: string;
  tasks: MaintainerTaskPlanRow[];
}

/** GET /task-plan on the maintainer — one board read; nothing is
 *  arranged or started. The Orchestration board annotates its queue
 *  rows with it ("waits for …"). FACE: `queue` reads the graph through
 *  the proactive queue driver's OWN rule — a dependency whose
 *  persisting gap the arranger scheduled (cleared for the queue)
 *  counts as loaded there, so a queue row never claims to wait on a
 *  dependency the queue itself will not run (the nightly chain passes
 *  still retry the gap first — `face=chain`, the default, is that
 *  evaluation). */
export function maintainerTaskPlan(): Promise<MaintainerTaskPlan> {
  return maintainerFetch<MaintainerTaskPlan>(
    "/task-plan?face=queue", { method: "GET" }, 5_000);
}

/** POST /stage-completeness/check on the maintainer — re-read every
 *  stage's gap views live, persist, return (the reader is bounded by
 *  its own statement timeout + wall-clock budget; the client timeout
 *  rides just past it). */
export function maintainerStageCompletenessCheck(): Promise<MaintainerStageCompleteness> {
  return maintainerFetch<MaintainerStageCompleteness>(
    "/stage-completeness/check",
    { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" },
    620_000,
  );
}

/** POST /jobs/{name}/run on the maintainer — trigger one maintenance
 *  job on demand. */
export function maintainerRunJob(
  name: string,
  body?: { force?: boolean; tiers?: string[]; gates?: boolean },
): Promise<MaintainerJobResult> {
  return maintainerFetch<MaintainerJobResult>(
    `/jobs/${encodeURIComponent(name)}/run`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body ?? {}),
    },
    300_000,
  );
}

