/**
 * GET /orchestration/board + POST /orchestration/arrange — the
 * ARRANGEMENT BOARD: what the maintainer arranged to run vs skip
 * (monitor.orchestration_task_state, written by the monitor area's
 * OrchestrationArranger off each service's service_config freq — or,
 * for a service that declares one, its data pre-check), shown as the
 * Monitor UI's Orchestration page's three sections — running
 * (heartbeat-live), the to-run queue, and the recently-no-need rows —
 * each row enriched with its service_config cadence (schedule / config
 * source), the data pre-check's reading behind the verdict (basis +
 * the absent / staged sessions), and its non-daily completeness state
 * (the queue's missing / attempts tooltip).
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import { HttpError, wrapAsync } from "../../lib/http.js";
import { query } from "../../services/infra/db.service.js";
import { renderSqlView } from "@api/lib/sql-views";
import {
  maintainerTaskPlan,
  monitorArrangementRefresh,
  monitorOnTaskRunner,
  monitorPipelineRunning,
  type MonitorArrangementRefresh,
} from "../../services/infra/monitor-client.service.js";
import {
  readServiceConfig,
  type ServiceConfigEntry,
} from "../../services/infra/static-config.service.js";
import {
  DAILY_RERUN_WINDOW_MS,
  reapDeadLedgerRuns,
} from "./_shared.js";
import { rollToCnTradingDayMs } from "../../lib/trading-calendar.js";

const router = Router();

// ---------------------------------------------------------------------------
//  The LIVE next-due boundary — the TS mirror of the monitor arranger's
//  boundary rule (server_cluster/monitor/arrangement.py
//  `_calendar_due_at` over _common/service_heartbeat.daily_due_at; keep
//  in sync: daily is the service's own start_time boundary — never
//  earlier than the rolling 1h rerun window (DAILY_RERUN_WINDOW_MS) —
//  a daily DOWNLOAD's boundary rolls off a weekend / public holiday to
//  the next trading day (lib/trading-calendar.ts, the 2026-12-12 rule);
//  the other freqs stay Shanghai-calendar anchored)
// ---------------------------------------------------------------------------

/** Asia/Shanghai is a fixed UTC+8 offset (no DST) — local calendar
 *  arithmetic is plain Date.UTC over the +8h-shifted fields. */
const SHANGHAI_OFFSET_MS = 8 * 60 * 60 * 1000;
/** The daily start_time fallback — the TS mirror of
 *  _common/service_heartbeat.DEFAULT_START_TIME (a service without a
 *  valid `start_time` in its config chain). */
const DEFAULT_START_TIME = "15:30";
/** The freqs whose verdict a calendar boundary decides (mirror of the
 *  arranger's _BOUNDARY_FREQS). */
const BOUNDARY_FREQS = new Set([
  "daily",
  "weekly",
  "monthly",
  "quarterly",
  "semiannually",
  "annually",
  "once",
]);

/** A Shanghai-local wall-clock instant from local Y/M/D (+HH:MM). */
function shanghaiLocalMs(
  y: number,
  m: number,
  d: number,
  hh = 0,
  mm = 0,
): number {
  return Date.UTC(y, m - 1, d, hh, mm) - SHANGHAI_OFFSET_MS;
}

/** The Shanghai-local Y/M/D of an instant (the +8h-shifted UTC getters). */
function shanghaiDateParts(t: number): { y: number; m: number; d: number } {
  const local = new Date(t + SHANGHAI_OFFSET_MS);
  return {
    y: local.getUTCFullYear(),
    m: local.getUTCMonth() + 1,
    d: local.getUTCDate(),
  };
}

/** The first daily `start_time` boundary (Shanghai wall clock) strictly
 *  after `lastSuccessMs` — today's when the last success predates it,
 *  else tomorrow's. */
function nextStartTimeMs(
  lastSuccessMs: number,
  startTime: string | null,
): number {
  const [hh, mm] = (startTime ?? DEFAULT_START_TIME)
    .split(":")
    .map((part) => Number(part));
  const local = new Date(lastSuccessMs + SHANGHAI_OFFSET_MS);
  const boundary =
    Date.UTC(
      local.getUTCFullYear(),
      local.getUTCMonth(),
      local.getUTCDate(),
      hh,
      mm,
      0,
      0,
    ) - SHANGHAI_OFFSET_MS;
  return boundary <= lastSuccessMs ? boundary + 24 * 60 * 60 * 1000 : boundary;
}

/** The next due boundary after `lastSuccessMs` for the service's
 *  config entry — what the NEXT arrangement pass would store as due_at
 *  (daily: the service's own start_time boundary, never earlier than
 *  the rolling 1h window; other freqs: the Shanghai-calendar
 *  boundary). NULL = no boundary: no own service_config file / resident
 *  or no-cadence freq (due every pass, the step decides), a satisfied
 *  once, or a never-succeeded service (also due every pass). A daily
 *  DOWNLOAD's boundary never lands on a weekend / public holiday —
 *  it rolls to the next trading day's same start_time (2026-12-12,
 *  the arranger's rule). */
function nextBoundaryMs(
  entry: ServiceConfigEntry | undefined,
  lastSuccessMs: number | null,
  service: string | null,
): number | null {
  const freq = entry?.freq ?? null;
  if (entry == null || freq == null || !BOUNDARY_FREQS.has(freq)) {
    return null;
  }
  if (freq === "once" || lastSuccessMs == null) {
    return null;
  }
  const { y, m, d } = shanghaiDateParts(lastSuccessMs);
  switch (freq) {
    case "daily": {
      // The SCHEDULED start (2026-12-11, user-directed "should not it
      // start from 17:00?"): the service's start_time boundary after the
      // last success — a 17:00 service that last ran at 21:01 is next due
      // at 17:00 tomorrow, not at 01:01 — and never earlier than the
      // rerun window's end (1h). The window alone is the arranger's
      // skip rule, not the start time. Mirror of
      // _common.service_heartbeat.daily_due_at, plus the arranger's
      // download roll (arrangement.py `_calendar_due_at`): a boundary
      // on a non-trading day moves to the next trading day's same
      // start_time.
      const boundary = Math.max(
        nextStartTimeMs(lastSuccessMs, entry.start_time),
        lastSuccessMs + DAILY_RERUN_WINDOW_MS,
      );
      return service != null && service.startsWith("downloads.")
        ? rollToCnTradingDayMs(boundary)
        : boundary;
    }
    case "weekly":
      return shanghaiLocalMs(y, m, d + 7);
    case "monthly":
      return m === 12 ? shanghaiLocalMs(y + 1, 1, 1) : shanghaiLocalMs(y, m + 1, 1);
    case "quarterly": {
      const qm = Math.floor((m - 1) / 3) * 3 + 4; // next quarter's 1st month
      const next =
        qm > 12 ? shanghaiLocalMs(y + 1, 1, 1) : shanghaiLocalMs(y, qm, 1);
      return next + 7 * 24 * 60 * 60 * 1000; // the quarter's one-week settle delay
    }
    case "semiannually":
      return m < 7 ? shanghaiLocalMs(y, 7, 1) : shanghaiLocalMs(y + 1, 1, 1);
    case "annually":
      return shanghaiLocalMs(y + 1, 1, 1);
    default:
      return null;
  }
}

/** WHAT an arrangement verdict rests on: calendar = the freq rule (the
 *  service declares no data pre-check); the rest are the nightly
 *  chain's data pre-check over the latest closed sessions. */
export type OrchestrationBasis =
  | "calendar"
  | "data_present"
  | "db_missing"
  | "csv_present"
  | "csv_missing"
  | "check_failed";

/** The data pre-check's session lists behind a verdict (ISO dates). */
export interface OrchestrationPreCheckDetail {
  kind?: "fetch" | "load" | "derive";
  /** The data table slices that were probed. */
  tables?: string[];
  /** The probed window's first / last expected session. */
  from?: string;
  to?: string;
  /** Expected sessions absent from every probed table slice. */
  missing?: string[];
  /** Absent sessions whose source csv is staged (a final file). */
  csv_present?: string[];
  /** Absent sessions whose source csv is not staged. */
  csv_missing?: string[];
  /** A multi-slice service: the sessions each lacking table slice
   *  misses (which exchange / family is behind). */
  slice_missing?: Record<string, string[]>;
  /** The probe's error (check_failed). */
  error?: string;
  /** The arranger's per-gap memory (2026-12-13, "clear due status"):
   *  when this gap — the evidence above, hashed — was first arranged
   *  due, and whether it has PERSISTED through a clean run (the row is
   *  then scheduled to its next start instead of staying due). */
  gap?: {
    first_arranged: string;
    signature: string;
    scheduled: boolean;
  };
}

interface BoardRow {
  service: string;
  tier: string;
  step: string;
  freq: string;
  priority: number;
  state: number;
  state_label: string | null;
  pc_basis_code: number;
  pc_basis_label: string | null;
  pc_missing_count: number;
  pc_missing_detail: OrchestrationPreCheckDetail | string | null;
  last_success_at: Date | null;
  /** The audit trail's newest normal-exit ended_at — the LIVE last
   *  success (the row's last_success_at is the arrange-time snapshot). */
  audit_last_success_at: Date | null;
  /** The audit trail's newest NON-normal exit ended_at — the failed
   *  status's clock (a task whose newest outcome is a failure stays in
   *  the to-run queue). */
  last_failure_at: Date | null;
  due_at: Date | null;
  arranged_at: Date | null;
  updated_at: Date;
  pid: number | null;
  hb_started_at: Date | null;
  beat_at: Date | null;
  beat_age_s: number | null;
  /** The child-REPORTED progress (the heartbeat row's Phase 4 up
   *  channel) — phase/state codes decoded through the label index, the
   *  report time and its age, and the raw payload jsonb. */
  hb_progress_phase: number | null;
  hb_progress_phase_label: string | null;
  hb_progress_state: number | null;
  hb_progress_state_label: string | null;
  hb_progress_payload: Record<string, unknown> | null;
  hb_progress_at: Date | null;
  hb_progress_age_s: number | null;
  nd_state_code: number | null;
  nd_state_label: string | null;
  missing_count: number | null;
  attempts: number | null;
  next_check_at: Date | null;
  nd_run_state_code: number | null;
  nd_run_state_label: string | null;
  nd_chunk_kind: string | null;
  nd_chunks_total: number | null;
  nd_chunks_done: number | null;
  nd_chunks_failed: number | null;
  nd_units_total: number | null;
  nd_units_done: number | null;
  nd_units_failed: number | null;
  nd_ledger_finished: boolean | null;
  nd_remaining_chunks: string[] | null;
  nd_remaining_units: string[] | null;
  p95_run_s: number | null;
  last_run_s: number | null;
  success_since_arranged: boolean;
}

/** One board task — the wire shape all three sections share (the UI's
 *  rows expand into the per-service run-trend off `service`). */
export interface OrchestrationBoardTask {
  service: string;
  tier: string;
  step: string;
  freq: string;
  priority: number;
  planState: "unknown" | "due" | "not_due";
  stateCode: number;
  /** The evidence behind the verdict (see OrchestrationBasis). */
  basis: OrchestrationBasis;
  /** The sessions the pre-check's verdict turns on (to fetch / to
   *  load / absent); 0 under the calendar rule. */
  missingCount: number;
  /** The pre-check's session lists (null under the calendar rule). */
  missingDetail: OrchestrationPreCheckDetail | null;
  /** The service's last successful exit — LIVE from the audit trail
   *  (monitor.service_audit), not the arrangement row's arrange-time
   *  snapshot, so the row aligns with its run trend. */
  lastSuccessAt: string | null;
  /** The LIVE next due boundary — recomputed at every board poll from
   *  the live last success + the service_config freq (daily: the
   *  service's own start_time boundary after that success, never
   *  earlier than the rolling 1h window — the arranger rule's TS
   *  mirror), so a run that landed after the last arrangement pass
   *  still moves the boundary (NULL = no boundary: never succeeded / no
   *  own config / occasionally / on_demand / once). */
  dueAt: string | null;
  arrangedAt: string | null;
  successSinceArranged: boolean;
  /** The audit trail's newest NON-normal exit (null = none on record).
   *  With `failed`, the queue's Status column shows the failed chip. */
  lastFailureAt: string | null;
  /** The task's newest audit outcome is a FAILURE (newer than its
   *  newest success, or it never succeeded): it stays in the to-run
   *  queue whatever would otherwise hold or demote it, until a run
   *  exits normally. */
  failed: boolean;
  /** Live-heartbeat join — present only in the running section. */
  pid: number | null;
  startedAt: string | null;
  beatAt: string | null;
  beatAgeS: number | null;
  /** The child-REPORTED progress at its last safe checkpoint (the
   *  heartbeat's Phase 4 up channel, decoded through the label index) —
   *  the running row's live progress bar's data; nulls when the child
   *  never reported. */
  progressPhase?: string | null;
  progressState?: string | null;
  progressAt?: string | null;
  progressAgeS?: number | null;
  /** Non-daily completeness join (nulls when the task has no row). */
  ndState: string | null;
  ndMissingCount: number | null;
  ndAttempts: number | null;
  ndNextCheckAt: string | null;
  /** The chunk-progress repair (2026-12-05): the chunked-run state
   *  (idle | running | interrupted | done | failed — null = never ran
   *  through the chunk engine) + the ledger's counts, the queue rows'
   *  progress-bar data. */
  ndRunState: string | null;
  ndChunkKind: string | null;
  ndChunksTotal: number;
  ndChunksDone: number;
  ndChunksFailed: number;
  /** The ledger's data-unit level (2026-12-06): one report period per
   *  code for the report crawls — the fine grain of "what is done, what
   *  remains". */
  ndUnitsTotal: number;
  ndUnitsDone: number;
  ndUnitsFailed: number;
  /** "Is it all finished?" — every ledger row (chunks and units) done.
   *  Null = the task never ran through the chunk engine. */
  ndLedgerFinished: boolean | null;
  /** What remains, failed first, capped (25 per level): the not-done
   *  chunks at the resume grain, the not-done units ('<parent>/<unit>')
   *  at the data grain. */
  ndRemainingChunks: string[];
  ndRemainingUnits: string[];
  /** p95 run duration in seconds — the duration 95% of the service's
   *  last 20 completed normal-exit runs finished within (null when the
   *  service has no such run on record). */
  p95RunS: number | null;
  /** The most recent completed run's duration in seconds (any exit —
   *  null when the service has no completed run on record). */
  lastRunS: number | null;
  /** service_config cadence enrichment. */
  schedule: string | null;
  sourceRef: string | null;
  /** The tasks whose data must be loaded before this one starts — the
   *  service_config `dependent_prev_task` (the nightly task engine's
   *  dependency graph, 2026-12-13): service names, rooted dotted
   *  prefixes, or bare orchestration tier names. Static from the
   *  config tree — shown on the expanded row whatever the maintainer's
   *  live verdict (`taskPlan`) says. */
  dependentPrevTask: string[];
  /** Why the task sits in its section: the queue — the pre-check reading
   *  that made it due (null when the calendar rule decided); no-need —
   *  what holds it (null in the running section). */
  reason: string | null;
  /** The nightly task engine's live evaluation of this task (the
   *  maintainer's GET /task-plan, 2026-12-13): its start band, the
   *  service_config dependent_prev_task entries, what it WAITS ON and
   *  why it is not starting. Absent when the maintainer is unreachable
   *  or the task is outside the nightly chain's graph. */
  taskPlan?: {
    state: string;
    band: number;
    dependentPrevTask: string[];
    waitingOn: string[];
    reason: string;
    /** A repair row — due on missing-data evidence (stored at repair
     *  priority; the queue runs it first). */
    missingData?: boolean;
    /** Every dependency the graph resolved for this task — the entries
     *  plus the tier `after` ordering, resolved into service names (the
     *  queue row's dependency-chain face). */
    dependsOn?: string[];
    /** The arrangement row's next scheduled start (null = no
     *  boundary). */
    dueAt?: string | null;
  };
}

function isoOrNull(d: Date | null): string | null {
  return d != null ? d.toISOString() : null;
}

function preCheckDetail(
  raw: OrchestrationPreCheckDetail | string | null,
): OrchestrationPreCheckDetail | null {
  return typeof raw === "string" ? (JSON.parse(raw) as OrchestrationPreCheckDetail) : raw;
}

function sessions(n: number): string {
  return `${n} session${n === 1 ? "" : "s"}`;
}

/** The queue line of a task the data pre-check put there — which
 *  sessions the verdict turns on (null when the calendar rule decided).
 *  A row due on MISSING data is stored at repair priority (the
 *  arranger's bonus — the queue runs repairs first), which its line
 *  says. */
function dueReason(r: BoardRow): string | null {
  switch (r.pc_basis_label) {
    case "db_missing":
      return `db missing ${sessions(r.pc_missing_count)} — repair priority`;
    case "csv_missing":
      return `to fetch ${sessions(r.pc_missing_count)} — no final csv — repair priority`;
    case "csv_present":
      return `to load ${sessions(r.pc_missing_count)} — csv staged — repair priority`;
    case "check_failed":
      return "pre-check failed — runs fail-open";
    default:
      return null;
  }
}

/** The no-need line: what the data pre-check found when it holds the
 *  task (a pre-checked task never sits here on the calendar rule). */
const HELD_BY_PRE_CHECK: Partial<Record<OrchestrationBasis, string>> = {
  data_present: "data present (pre-check)",
  csv_present: "csv staged — its build loads it",
  csv_missing: "awaiting source csv — runs after its download",
};

/** The no-need line of a gap that persisted through a clean run (the
 *  arranger's gap memory): its due status is cleared for the queue
 *  until the row's next scheduled start — the queue driver leaves it
 *  alone, the chain passes (nightly, 07:15 backfill) still retry it,
 *  and a dependency's repaired data re-arms it. */
const SCHEDULED_GAP = "gap persists after a clean run — the next chain pass retries it (cleared for the queue)";

/** Whether the row's NEWEST audit outcome is a failure (its newest
 *  non-normal exit is newer than its newest success, or it never
 *  succeeded): the task stays in the to-run queue until a run exits
 *  normally. */
function isFailed(r: BoardRow, lastOkMs: number | null): boolean {
  const lastFailMs = r.last_failure_at?.getTime() ?? null;
  return lastFailMs != null && (lastOkMs == null || lastFailMs > lastOkMs);
}

/** Why a FAILED task is in the to-run queue: the pre-check reading
 *  behind the verdict when there is one (the data it did not finish
 *  writing), else the explicit failure line under the calendar rule. */
function failedReason(r: BoardRow): string {
  return dueReason(r) ?? "last run failed — queued for the next retry";
}

/** Whether the row's verdict carries a scheduled (cleared) gap. */
function scheduledGap(r: BoardRow): boolean {
  return preCheckDetail(r.pc_missing_detail)?.gap?.scheduled === true;
}

/** Read the joined board rows and classify the three sections. A
 *  never-written table bootstraps itself through one arrangement pass
 *  (fresh deploys — the nightly chain arranges nightly thereafter). */
async function loadBoard(): Promise<{
  running: OrchestrationBoardTask[];
  queue: OrchestrationBoardTask[];
  noNeed: OrchestrationBoardTask[];
}> {
  const readBoardRows = async (): Promise<BoardRow[]> => {
    const { sql, params } = renderSqlView(
      "data_viz/api/routes/monitor/orchestration_board",
    );
    const rows = await query<BoardRow>(sql, params);
    return rows.rows;
  };
  // The dead-run reap (2026-12-06): a chunked run whose child died
  // must read interrupted on the poll after it died — not stay
  // `running` until the Saturday evaluate pass (the only regular
  // reaper before this). Throttled + best effort (see _shared.ts): an
  // unreachable monitor area leaves the rows as they are.
  await reapDeadLedgerRuns();
  let rows = await readBoardRows();
  if (rows.length === 0) {
    try {
      await monitorArrangementRefresh();
      rows = await readBoardRows();
    } catch {
      // An unreachable monitor area leaves the empty board — surfaced
      // by the arrange route, not silently retried on every poll.
    }
  }
  const configByService = new Map(
    readServiceConfig().map((entry) => [entry.service, entry]),
  );
  const toTask = (
    r: BoardRow,
    reason: string | null,
    dueMs: number | null,
    lastOkMs: number | null,
  ): OrchestrationBoardTask => {
    const entry = configByService.get(r.service);
    return {
      service: r.service,
      tier: r.tier,
      step: r.step,
      freq: r.freq,
      priority: r.priority,
      planState: (r.state_label as OrchestrationBoardTask["planState"]) ?? "unknown",
      stateCode: r.state,
      basis: (r.pc_basis_label as OrchestrationBasis) ?? "calendar",
      missingCount: r.pc_missing_count,
      missingDetail: preCheckDetail(r.pc_missing_detail),
      // LIVE values (2026-12-09): the audit trail's last success and the
      // calendar boundary recomputed after it — the row's own
      // last_success_at / due_at are the arrange-time snapshots and go
      // stale the moment a run lands without a fresh arrangement pass.
      lastSuccessAt: isoOrNull(lastOkMs != null ? new Date(lastOkMs) : null),
      dueAt: isoOrNull(dueMs != null ? new Date(dueMs) : null),
      arrangedAt: isoOrNull(r.arranged_at),
      successSinceArranged: r.success_since_arranged,
      lastFailureAt: isoOrNull(r.last_failure_at),
      failed: isFailed(r, lastOkMs),
      pid: r.pid,
      startedAt: isoOrNull(r.hb_started_at),
      beatAt: isoOrNull(r.beat_at),
      beatAgeS: r.beat_age_s,
      progressPhase: r.hb_progress_phase_label,
      progressState: r.hb_progress_state_label,
      progressAt: isoOrNull(r.hb_progress_at),
      progressAgeS: r.hb_progress_age_s,
      ndState: r.nd_state_label,
      ndMissingCount: r.missing_count,
      ndAttempts: r.attempts,
      ndNextCheckAt: isoOrNull(r.next_check_at),
      ndRunState: r.nd_run_state_label,
      ndChunkKind: r.nd_chunk_kind,
      ndChunksTotal: r.nd_chunks_total ?? 0,
      ndChunksDone: r.nd_chunks_done ?? 0,
      ndChunksFailed: r.nd_chunks_failed ?? 0,
      ndUnitsTotal: r.nd_units_total ?? 0,
      ndUnitsDone: r.nd_units_done ?? 0,
      ndUnitsFailed: r.nd_units_failed ?? 0,
      ndLedgerFinished: r.nd_ledger_finished ?? null,
      ndRemainingChunks: r.nd_remaining_chunks ?? [],
      ndRemainingUnits: r.nd_remaining_units ?? [],
      p95RunS: r.p95_run_s,
      lastRunS: r.last_run_s,
      schedule: entry?.schedule ?? null,
      sourceRef: entry?.source_ref ?? null,
      dependentPrevTask: entry?.dependent_prev_task ?? [],
      reason,
    };
  };
  const running: OrchestrationBoardTask[] = [];
  const queue: OrchestrationBoardTask[] = [];
  const noNeed: OrchestrationBoardTask[] = [];
  const nowMs = Date.now();
  for (const r of rows) {
    // The LIVE calendar values (2026-12-09): the arrangement row only
    // refreshes at the next arrange pass, so a run that landed after it
    // left the row's last_success_at / due_at stale — the board kept
    // showing a pre-run "last run" and a pre-run "next due" while the
    // run trend (the audit trail) showed the fresh run. Both read LIVE:
    // the audit trail's last successful exit (audit_last_success_at,
    // falling back to the row's snapshot under an audit retention purge)
    // and the boundary the arranger's rule computes after it.
    const entry = configByService.get(r.service);
    const lastOkMs =
      (r.audit_last_success_at ?? r.last_success_at)?.getTime() ?? null;
    const dueMs = nextBoundaryMs(entry, lastOkMs, r.service);
    // FAILED (2026-12-13, user-directed "if a task failed, it should
    // still be in the to run queue"): the task's newest audit outcome
    // is a non-normal exit. It stays in the TO-RUN QUEUE — with its
    // Why due (the pre-check reading behind the verdict, or the
    // explicit failed line under the calendar rule) and the Status
    // column's failed chip — whatever would otherwise hold or demote
    // it: a pre-check that flipped to data_present after a partial
    // write, a calendar window that still holds, a satisfied gap. It
    // leaves the queue only when a run exits normally (the same test
    // the queue itself keys on). A LIVE row outranks this — it is
    // being retried right now and shows under running.
    const failed = isFailed(r, lastOkMs);
    // A calendar-ruled DAILY task whose SCHEDULED start is still ahead
    // sits under no-need whatever its stored state (2026-12-11): the
    // arranger's daily state is the 1h skip rule — a chain or backfill
    // pass may re-run the service before its start — while the live
    // boundary here is its start_time. It joins the queue only once
    // that start has passed.
    const calendarDaily =
      r.freq === "daily" &&
      (r.pc_basis_label == null || r.pc_basis_label === "calendar");
    if (r.pid != null) {
      running.push(toTask(r, null, dueMs, lastOkMs));
      continue;
    }
    if (failed) {
      queue.push(toTask(r, failedReason(r), dueMs, lastOkMs));
      continue;
    }
    if (r.pid == null && calendarDaily && dueMs != null && dueMs > nowMs) {
      noNeed.push(toTask(r, "within freq window", dueMs, lastOkMs));
      continue;
    }
    if (r.state_label === "due") {
      if (!r.success_since_arranged) {
        // Arranged due and nothing has exited normally since — the
        // chain's pending work (a pre-check reading says why it is due).
        queue.push(toTask(r, dueReason(r), dueMs, lastOkMs));
      } else if (dueMs != null && dueMs <= nowMs) {
        // Ran since the arrangement and the window it opened has since
        // elapsed — due again (what the next arrange pass would
        // compute): queued, not parked under no-need with a past due
        // timestamp.
        queue.push(toTask(r, "past due — queued for next run", dueMs, lastOkMs));
      } else {
        // The no-need demotion: the arrangement's window restarted (its
        // new window still holds, or the service has no boundary).
        noNeed.push(toTask(r, "ran since arranged", dueMs, lastOkMs));
      }
      continue;
    }
    // Past-due promotion (2026-12-08, LIVE boundary 2026-12-09): a
    // not-due task whose calendar window has elapsed — and whose
    // arrangement predates that boundary — is due now; promote it into
    // the to-run queue instead of leaving it under "Recently no need"
    // with a past due timestamp. The live boundary recomputes after
    // every post-arrange success, so a re-run inside its new window
    // stays held where the stale stored due_at used to queue it.
    const arrangedMs = r.arranged_at != null ? r.arranged_at.getTime() : null;
    const pastDueNotRun =
      dueMs != null &&
      dueMs <= nowMs &&
      (arrangedMs == null || arrangedMs < dueMs);
    if (pastDueNotRun) {
      queue.push(toTask(r, "past due — queued for next run", dueMs, lastOkMs));
      continue;
    }
    // The no-need section — why: a gap the arranger has CLEARED (it
    // persisted through a clean run: the row waits for its next
    // scheduled start); else what the data pre-check found for a
    // pre-checked service (its data is present, its csv is staged for
    // the build, or it waits for its download); else the calendar rule
    // — a window that still holds, or a satisfied once.
    const preChecked = r.pc_basis_label as OrchestrationBasis | null;
    const reason = scheduledGap(r)
      ? SCHEDULED_GAP
      : HELD_BY_PRE_CHECK[preChecked ?? "calendar"] ??
        (r.freq === "once"
          ? "once — done"
          : dueMs != null
            ? "within freq window"
            : "no window");
    noNeed.push(toTask(r, reason, dueMs, lastOkMs));
  }
  // The no-need section reads most-recent first (the freshest
  // arrangement / success at the top); running + queue keep the view's
  // priority-desc order from the SQL.
  noNeed.sort((a, b) =>
    (b.lastSuccessAt ?? b.arrangedAt ?? "").localeCompare(
      a.lastSuccessAt ?? a.arrangedAt ?? "",
    ),
  );
  return { running, queue, noNeed };
}

/** Annotate every board row with the nightly TASK ENGINE's live
 *  evaluation (the maintainer's GET /task-plan?face=queue — the
 *  dependency graph over service_config dependent_prev_task read
 *  through the PROACTIVE QUEUE's own rule, 2026-12-13): a queued row
 *  then says what it waits for instead of only that it is due. The
 *  queue face matters on a gap-scheduled dependency — the arranger
 *  cleared its due status for the queue, so its dependent's data
 *  counts as loaded THERE (the chain face would still hold it for the
 *  retry the nightly passes owe). FAIL-SOFT: the board is the page's
 *  poll and must never hang on the maintainer — an unreachable
 *  maintainer (it restarts off the same edits) leaves the rows
 *  unannotated. */
async function attachTaskPlan(board: {
  running: OrchestrationBoardTask[];
  queue: OrchestrationBoardTask[];
  noNeed: OrchestrationBoardTask[];
}): Promise<void> {
  let plan: Awaited<ReturnType<typeof maintainerTaskPlan>>;
  try {
    plan = await maintainerTaskPlan();
  } catch {
    return;
  }
  const byService = new Map(plan.tasks.map((t) => [t.service, t]));
  for (const task of [...board.running, ...board.queue, ...board.noNeed]) {
    const row = byService.get(task.service);
    if (row == null) continue;
    task.taskPlan = {
      state: row.state,
      band: row.band,
      dependentPrevTask: row.dependent_prev_task,
      waitingOn: row.waiting_on,
      reason: row.reason,
      missingData: row.missing_data === true,
      dependsOn: row.depends_on,
      dueAt: row.due_at ?? null,
    };
  }
}

/** GET /api/monitor/orchestration/task-plan — the nightly task
 *  engine's live read-only evaluation of the daily chain's dependency
 *  graph, read through the PROACTIVE QUEUE's rule (face=queue), passed
 *  through from the maintainer. The board's row expansion fetches it
 *  for the dependency-chain face (each node colored by its live
 *  state). Rows are mapped to the camelCase contract the board's own
 *  annotation uses — the strip reads `waitingOn` / `dependsOn`, so a
 *  verbatim spread of the maintainer's snake_case payload would render
 *  `undefined` into every node's blocking test (a whole-page unmount,
 *  found live 2026-12-13). Fail-soft 502: an unreachable maintainer
 *  (it restarts off the same edits) renders as the strip's own error
 *  line, never a page-wide failure. */
router.get("/orchestration/task-plan", wrapAsync(async (_req: Request, res: Response) => {
  try {
    const plan = await maintainerTaskPlan();
    res.json({
      success: true,
      generatedAt: new Date().toISOString(),
      tiers: plan.tiers,
      face: plan.face ?? "queue",
      tasks: plan.tasks.map((t) => ({
        service: t.service,
        tier: t.tier,
        steps: t.steps,
        band: t.band,
        priority: t.priority,
        dependentPrevTask: t.dependent_prev_task,
        dependsOn: t.depends_on ?? [],
        dueAt: t.due_at ?? null,
        missingData: t.missing_data === true,
        state: t.state,
        waitingOn: t.waiting_on,
        reason: t.reason,
      })),
    });
  } catch (err) {
    throw new HttpError(
      502,
      "UPSTREAM_FAILED",
      err instanceof Error ? err.message : String(err),
    );
  }
}));

/** GET /api/monitor/orchestration/board — the three sections over the
 *  arrangement table: running = heartbeat-live services; queue =
 *  arranged due and not yet successfully run; noNeed = the rest with
 *  the reason. Light join read — polled by the page like the stream. */
router.get("/orchestration/board", wrapAsync(async (_req: Request, res: Response) => {
  try {
    const board = await loadBoard();
    await attachTaskPlan(board);
    res.json({ success: true, generatedAt: new Date().toISOString(), ...board });
  } catch (err) {
    throw new HttpError(
      500,
      "INTERNAL",
      err instanceof Error ? err.message : String(err),
    );
  }
}));

/** POST /api/monitor/orchestration/arrange — one arrangement pass over
 *  every tier file (the monitor area's Shanghai-calendar freq rule,
 *  plus each service's data pre-check where one is declared), then the
 *  refreshed board. What the nightly chain's per-tier arrange side
 *  does, on demand.
 *  ALLOWED while a chain pass is executing since the monitor's
 *  2026-12-13 arranger (2026-12-13 — it used to be refused for a pass's
 *  whole length, ten hours and more with the QA builds in the chain):
 *  the arranger serializes passes itself (a second one waits for the
 *  first), the task engine retries a turned-away arrange, and — what
 *  the old refusal really protected — a row that ran clean against a
 *  persisting gap is SCHEDULED there (the gap memory), so a manual pass
 *  re-arms nothing the pass already did. On a monitor not yet restarted
 *  onto it the old refusal stands: that arranger re-arms every holed
 *  row at each pass, and the chain's stage gate would read the rows the
 *  pass just ran as queued again. */
router.post("/orchestration/arrange", wrapAsync(async (_req: Request, res: Response) => {
  if (await monitorPipelineRunning() && !(await monitorOnTaskRunner())) {
    throw new HttpError(
      409,
      "CONFLICT",
      "a nightly chain pass is running on a monitor not yet restarted " +
        "onto the 2026-12-13 arranger — a manual pass would re-arm the rows " +
        "that already ran clean against a persisting gap and cost the pass " +
        "an extra round of them. Arrange now works during a pass once the " +
        "monitor has restarted; the board keeps refreshing on its own.",
    );
  }
  let arranged: MonitorArrangementRefresh;
  try {
    arranged = await monitorArrangementRefresh();
  } catch (err) {
    throw new HttpError(
      502,
      "UPSTREAM_FAILED",
      err instanceof Error ? err.message : String(err),
    );
  }
  const board = await loadBoard();
  await attachTaskPlan(board);
  res.json({
    success: true,
    generatedAt: new Date().toISOString(),
    arranged: {
      tiers: arranged.tiers,
      services: arranged.services,
      due: arranged.due,
      notDue: arranged.not_due,
      notDueServices: arranged.not_due_services,
      byBasis: arranged.by_basis ?? {},
      checkFailedServices: arranged.check_failed_services ?? [],
      /** Due on missing data — stored at repair priority (the queue
       *  runs them first). */
      repaired: arranged.repaired_services ?? [],
      /** Gaps that persisted through a clean run — their due status
       *  cleared until the next scheduled start. */
      scheduled: arranged.scheduled_services ?? [],
    },
    ...board,
  });
}));

export default router;
