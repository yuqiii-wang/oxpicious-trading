/**
 * API client for the stream monitor page (/api/monitor).
 */
import { fetchJson } from "./_cache";

/** One service's self-sampled resource footprint (the 2026-11-27
 *  resource monitor — _common/service_metrics.py rides every registered
 *  process's heartbeat beat; per-process GPU memory is only knowable
 *  from INSIDE a process under WSL, so every number is the process's
 *  own report). */
export interface ServiceResource {
  /** Process CPU over the last beat window (~60s) as a percent of the
   *  WHOLE machine (0-100 = every logical core busy); the process
   *  itself only — children are their own registered services. */
  cpuPct: number | null;
  /** Resident set size in bytes (pinned / CPU-offloaded model memory
   *  included). */
  rssBytes: number | null;
  /** Allocator-reported device memory in bytes (torch reserved + RMM
   *  tracked + CuPy pool). null = the process loaded no GPU allocator
   *  module. Excludes the fixed CUDA-context baseline. */
  vramBytes: number | null;
  /** Peaks of the life on the row — run-to-date while it runs, the last
   *  run's once it stopped (monitor.service_resource_audit). */
  peakCpuPct: number | null;
  peakRssBytes: number | null;
  peakVramBytes: number | null;
  /** The row's pid held GPU memory at the host reporter's last sample
   *  (nvidia-smi's compute-app list, ~60s old). */
  gpuActive: boolean;
}

/** The HOST-LEVEL snapshot — reported by ONE process (the monitor area
 *  server, _common/service_metrics.py HOST_REPORTER_SERVICE): the WSL VM
 *  memory, the machine-wide CPU, and the device-wide GPU memory /
 *  utilization. `beatAt` is the snapshot's age. */
export interface HostResource {
  beatAt: string;
  memTotalBytes: number | null;
  memAvailBytes: number | null;
  /** Machine-wide busy share over the reporter's beat window (null on
   *  its first beat). */
  cpuPct: number | null;
  /** 1 / 5 / 15-minute load averages. */
  loadAvg: number[];
  /** Device-wide GPU memory summed over the listed devices. */
  gpuUsedBytes: number | null;
  gpuTotalBytes: number | null;
  gpuUtilPct: number | null;
}

/** Liveness state of one resident process (the Service Monitor page's
 * first table — the always-on services the stream watchdog supervises;
 * the category used to be called "stream services"). "paused" = the
 * child reports a deliberate pause (2026-11-21 Phase 4 command
 * channel) — a legal state, not a wedge. */
export type ResidentProcessState = "live" | "paused" | "stale" | "stopped" | "down";

export interface ResidentProcessStatus {
  service: string;
  scope: string;
  subScope: string | null;
  pid: number | null;
  startedAt: string | null;
  beatAt: string | null;
  beatAgeS: number | null;
  status: ResidentProcessState;
  stopReason: string | null;
  isNormalExit: boolean | null;
  stoppedAt: string | null;
  restarts24h: number;
  /** monitor.service_heartbeat.live_parallel / the max_parallel cap from
   *  the static JSON config (a registration auto-exits past the cap). */
  liveParallel: number | null;
  maxParallel: number | null;
  /** The child-REPORTED progress at its last safe checkpoint (2026-11-21
   *  control unification Phase 4; index-decoded labels — null = never
   *  reported). The DERIVED per-asset progress rides the fleet fold
   *  (fetchMonitorFleet), not this DB read. */
  progressPhase?: string | null;
  progressState?: string | null;
  progressAt?: string | null;
  progressAgeS?: number | null;
  /** The resource footprint (null before the process's first sampled
   *  beat / on a never-run row). */
  res?: ServiceResource | null;
}

/** Batch pipeline process — LAST-RUN state from the heartbeat table.
 * "never" marks a registered service (service_config tree) with no
 * heartbeat row at all — it has never run (pid / timestamps null). */
export type ProcessState = "running" | "stale" | "stopped" | "never";

export interface ProcessStatus {
  service: string;
  scope: string;
  subScope: string | null;
  /** null only on "never" rows (no process ever). */
  pid: number | null;
  startedAt: string | null;
  beatAt: string | null;
  beatAgeS: number | null;
  status: ProcessState;
  stopReason: string | null;
  isNormalExit: boolean | null;
  stoppedAt: string | null;
  liveParallel: number | null;
  maxParallel: number | null;
  /** The task's start cadence from the service_config/ static tree
   *  (database/sql/monitoring/static/service_config/); "on_demand" for
   *  services without their own file; null for a resident (always
   *  lives — cadence does not apply). */
  freq: string | null;
  /** The freq's supposed-run window in ms (null = no checkable period:
   *  resident / occasionally / on_demand / once) — a Last beat older
   *  than this renders amber (overdue vs the cadence). */
  freqPeriodMs: number | null;
  /** The service_config's own daily start time "HH:MM" Asia/Shanghai —
   *  what time of day a due run starts (null = the code fallback 15:30;
   *  only the daily freq consumes it). */
  startTime: string | null;
  /** Human-readable timing detail from the same tree entry. */
  schedule: string | null;
  notes: string | null;
  sourceRef: string;
  /** The tasks whose data must be loaded before this one starts — the
   *  service_config `dependent_prev_task` (the nightly task engine's
   *  dependency graph, 2026-12-13): service names, rooted dotted
   *  prefixes, or bare orchestration tier names. Empty = starts on its
   *  own verdict. */
  dependentPrevTask: string[];
  /** The child-REPORTED progress at its last safe checkpoint (Phase 4;
   *  index-decoded labels — null = never reported). A batch step wedged
   *  in one phase with a stale report is the pre-hung-kill caution. */
  progressPhase?: string | null;
  progressState?: string | null;
  progressAt?: string | null;
  progressAgeS?: number | null;
  /** The chunk-progress repair (2026-12-05): the service's chunked-run
   *  state (idle | running | interrupted | done | failed — null = never
   *  ran through the chunk engine), what a chunk key is, and the
   *  ledger's counts — the Pipeline-processes progress bar's data. */
  chunkRunState?: string | null;
  chunkKind?: string | null;
  chunkStartedAt?: string | null;
  chunkUpdatedAt?: string | null;
  chunksTotal?: number;
  chunksDone?: number;
  chunksFailed?: number;
  /** The ledger's data-unit level (2026-12-06): one report period per
   *  code for the report crawls. `ledgerFinished` answers "is it all
   *  finished?" off the whole ledger (null = never ran through the
   *  chunk engine); remaining* are the capped not-done samples. */
  unitsTotal?: number;
  unitsDone?: number;
  unitsFailed?: number;
  ledgerFinished?: boolean | null;
  remainingChunks?: string[];
  remainingUnits?: string[];
  /** The LAST run's resource footprint: cpuPct / rssBytes / vramBytes
   *  are its last sample, peak* its peaks (null = never sampled). */
  res?: ServiceResource | null;
}

/** One watchdog restart, from the trail merged into monitor.service_audit:
 *  the dead life's row closed with a 'watchdog restart: …' exit_reason. */
export interface StreamRestartEntry {
  service: string;
  scope: string | null;
  subScope: string | null;
  /** When the watchdog restarted the service = the dead life's ended_at. */
  restartedAt: string;
  /** The pid the restart replaced (the dead life's pid). */
  pid: number;
  reason: string;
}

export interface ServiceAuditEntry {
  id: string;
  service: string;
  scope: string;
  subScope: string | null;
  pid: number;
  startedAt: string;
  endedAt: string | null;
  exitReason: string | null;
  isNormalExit: boolean | null;
  /** The run's resource peaks (monitor.service_resource_audit samples of
   *  this life); absent on a run that predates the resource monitor. */
  peakCpuPct?: number | null;
  peakRssBytes?: number | null;
  peakVramBytes?: number | null;
}

export interface MonitorStreamResponse {
  success: true;
  generatedAt: string;
  staleAfterS: number;
  watchdog: ResidentProcessStatus | null;
  /** The resident processes: always-on pollers, db_health, the
   *  llm_agents daemons — everything the stream watchdog supervises,
   *  minus the watchdog itself. */
  services: ResidentProcessStatus[];
  processes: ProcessStatus[];
  recentRestarts: StreamRestartEntry[];
  /** The host-level snapshot (WSL RAM / machine CPU / device-wide GPU)
   *  from the host reporter's heartbeat row; null while the monitor
   *  area server has not yet reported. */
  host?: HostResource | null;
}

export interface ProcessRunsResponse {
  success: true;
  service: string;
  runs: ServiceAuditEntry[];
}

/** Heartbeat state of all monitored services + the watchdog, plus the
 * batch pipeline processes' last-run state and the run audit trail.
 * A plain fetch, NOT fetchJson: this is the page's LIVE liveness poll
 * (30s cadence) — the shared cache's 10-min TTL would freeze every
 * status chip, pid and beat time after the first load, defeating the
 * auto-refresh the page advertises. */
export async function fetchStreamMonitor(): Promise<MonitorStreamResponse> {
  const res = await fetch("/api/monitor/stream");
  if (!res.ok) {
    throw new Error(`stream monitor failed: HTTP ${res.status}`);
  }
  return (await res.json()) as MonitorStreamResponse;
}

// ---------------------------------------------------------------------------
// The fleet fold (2026-11-21 control unification Phase 3) — the ONE
// aggregated query face: UI → Express /api/monitor/fleet → monitor
// /residents → per-area /processes?detail=1 (all server-side). No
// per-process call is ever made from the browser or the API.
// ---------------------------------------------------------------------------

/** The derived (missing-set oracle) progress of ONE poller asset —
 *  computed from the data tables at the owning server. */
export interface FleetAssetProgress {
  trade_date?: string | null;
  n_identity?: number;
  n_total_codes?: number;
  max_time?: string | null;
  n_codes_done?: number;
  close_reached?: boolean;
}

export interface FleetDerivedAsset {
  name?: string;
  identity_table?: string;
  intraday_table?: string;
  code_column?: string;
  exchange_column?: string | null;
  exchange?: string | null;
  progress?: FleetAssetProgress;
}

/** The unified detail payload ONE resident row carries (merged into the
 *  Service Monitor's resident rows by service name). */
export interface FleetProcessDetail {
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
  heartbeat?: {
    service: string;
    pid?: number | null;
    beat_age_s?: number | null;
    stop_reason?: string | null;
    is_normal_exit?: boolean | null;
    stopped_at?: string | null;
    live_parallel?: number | null;
    fingerprint_stale?: boolean | null;
    progress_phase?: number | null;
    progress_state?: number | null;
    progress_payload?: Record<string, unknown> | null;
    progress_at?: string | null;
    progress_age_s?: number | null;
  } | null;
  derived_progress?: {
    kind: string;
    detail: { assets?: FleetDerivedAsset[] } & Record<string, unknown>;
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

export interface MonitorFleetArea {
  service: string;
  area: string;
  base_url: string;
  reachable: boolean;
  error: string | null;
  residents: Array<
    {
      service: string;
      desired?: string | null;
      state?: string | null;
      pid?: number | null;
      /** The unified detail payload (Phase 3 fold) when the area server
       *  answers it; absent on a pre-fold area server. */
      detail?: FleetProcessDetail | Record<string, unknown>;
    } & Record<string, unknown>
  >;
}

export interface MonitorFleetResponse {
  success: true;
  generatedAt: string;
  fleet: {
    areas: MonitorFleetArea[];
    always_on: Array<{
      service: string;
      pid: number | null;
      beat_age_s: number | null;
      stale: boolean;
    }>;
  };
}

/** The fleet fold — the Service Monitor page's SECOND query (beside the
 *  DB-backed /stream): one aggregated call, refreshed on the same 30s
 *  cadence. A plain fetch, NOT fetchJson: the fold must track the fleet
 *  live (the shared cache's 10-min TTL would freeze progress after the
 *  first load). */
export async function fetchMonitorFleet(): Promise<MonitorFleetResponse> {
  const res = await fetch("/api/monitor/fleet");
  if (!res.ok) {
    throw new Error(`fleet fold failed: HTTP ${res.status}`);
  }
  return (await res.json()) as MonitorFleetResponse;
}

/** Run audit history of ONE pipeline process — fetched on demand when a
 * pipeline-process row is expanded. Append-only history, so the shared
 * client cache's 10-min TTL window is fine. */
export function fetchProcessRuns(
  service: string,
  limit = 10,
): Promise<ServiceAuditEntry[]> {
  return fetchJson<ProcessRunsResponse>(
    `/api/monitor/stream/runs?service=${encodeURIComponent(service)}&limit=${limit}`,
  ).then((r) => r.runs);
}

export interface DailyRunsResponse {
  success: true;
  /** The service the counts belong to (echoes the query param). */
  service: string;
  /** Shanghai-local day (YYYY-MM-DD) per index — gap-filled, so quiet
   * days are present with a zero count. */
  days: string[];
  /** Pipeline-run counts, index-aligned with `days`. */
  counts: number[];
  /** Non-normal exits per day, index-aligned with `days`. */
  abnormalCounts: number[];
}

export interface DayRunsResponse {
  success: true;
  date: string;
  runs: ServiceAuditEntry[];
}

/** Daily run counts of ONE service over the trailing window (GET
 * /api/monitor/stream/runs/daily) — the per-service run-trend curve the
 * monitor-scope shared ServiceRunTrend mounts (every service-row
 * expansion). A day-grain aggregate over append-only audit history
 * (today's bucket only grows), so the shared cache's 10-min TTL window
 * is fine. */
export function fetchDailyRunCounts(
  service: string,
  days = 90,
): Promise<DailyRunsResponse> {
  return fetchJson<DailyRunsResponse>(
    `/api/monitor/stream/runs/daily?service=${encodeURIComponent(service)}&days=${days}`,
  );
}

/** Every run of ONE Shanghai-local day across ALL services (GET
 * /api/monitor/stream/runs/day) — the day drill-down under the daily
 * run-count curve. Append-only history: shared-cache TTL fine. */
export function fetchDayRuns(
  date: string,
  limit = 2000,
): Promise<ServiceAuditEntry[]> {
  return fetchJson<DayRunsResponse>(
    `/api/monitor/stream/runs/day?date=${encodeURIComponent(date)}&limit=${limit}`,
  ).then((r) => r.runs);
}

/** One resource sample of a service (monitor.service_resource_audit row):
 *  the process's self-reported footprint at one beat. `host` is present
 *  only on the host reporter's own samples (the device-wide GPU line of
 *  its trend). */
export interface ResourceSample {
  sampledAt: string;
  pid: number;
  cpuPct: number | null;
  rssBytes: number | null;
  vramBytes: number | null;
  /** The beat window's high-water mark (sampled every 5s in memory) —
   *  present on samples written after the peak columns landed. */
  rssPeakBytes?: number | null;
  vramPeakBytes?: number | null;
  host: HostResource | null;
}

export interface ServiceResourcesResponse {
  success: true;
  service: string;
  /** The trailing-window length in hours (the route echoes the EFFECTIVE
   *  window: under a `since` query, now − since). */
  hours: number;
  /** The window's effective start (ISO) — the route echoes it whether the
   *  caller sent `hours` or `since`. */
  since?: string;
  /** True when the window holds more samples than the route's row cap —
   *  `samples` is then the NEWEST `limit` rows, not the whole window. */
  truncated?: boolean;
  /** Oldest first. */
  samples: ResourceSample[];
}

/** The resource TREND of ONE service (GET /api/monitor/stream/resources)
 *  — the CPU / RAM / VRAM curve the Service Monitor rows expand to. The
 *  window is the trailing `hours` (default 24) unless `since` is given:
 *  `since` = an explicit window start (ISO) — used for a stopped pipeline
 *  row, whose last run may be older than any trailing window (the server
 *  rejects one older than a year). A LIVE series (a new sample lands
 *  every beat), so a plain fetch, NOT fetchJson: the shared cache's
 *  10-min TTL would freeze the curve after the first expand. */
export async function fetchServiceResources(
  service: string,
  hours = 24,
  since?: string,
): Promise<ServiceResourcesResponse> {
  // `since` REPLACES `hours` on the wire — the two never ride together.
  const span = since != null
    ? `since=${encodeURIComponent(since)}`
    : `hours=${hours}`;
  const res = await fetch(
    `/api/monitor/stream/resources?service=${encodeURIComponent(service)}` +
      `&${span}`,
  );
  if (!res.ok) {
    throw new Error(`service resources failed: HTTP ${res.status}`);
  }
  return (await res.json()) as ServiceResourcesResponse;
}

// ---------------------------------------------------------------------------
// Computer health — GET /api/monitor/computer (the Computer tab)
// ---------------------------------------------------------------------------

/** One hardware sample of the WSL/Linux host (monitor.host_health row):
 *  the computer's memory (incl. the page cache the root watchdog
 *  reclaims), CPU + load, disk usage/throughput at one ~60s pass, plus
 *  the cache-watermark watchdog's state (label-decoded by the API) and
 *  its status payload verbatim. */
export interface ComputerSample {
  sampledAt: string;
  host: string;
  /** Sample mode: 0 intraday | 1 archive (static.label_dim
   *  'host_health_mode'; `isArchive` is the filter twin). */
  mode: number;
  isArchive: boolean;
  memTotalBytes: number;
  memFreeBytes: number | null;
  memAvailableBytes: number | null;
  memCachedBytes: number | null;
  memAnonBytes: number | null;
  memShmemBytes: number | null;
  memSlabReclaimableBytes: number | null;
  swapTotalBytes: number | null;
  swapFreeBytes: number | null;
  nonFreePct: number | null;
  cpuCount: number | null;
  cpuPct: number | null;
  cpuIowaitPct: number | null;
  load1: number | null;
  load5: number | null;
  load15: number | null;
  diskRootUsedBytes: number | null;
  diskRootTotalBytes: number | null;
  diskRootAvailBytes: number | null;
  diskEUsedBytes: number | null;
  diskETotalBytes: number | null;
  diskEAvailBytes: number | null;
  diskCUsedBytes: number | null;
  diskCTotalBytes: number | null;
  diskCAvailBytes: number | null;
  diskReadBps: number | null;
  diskWriteBps: number | null;
  watchdogState: number | null;
  watchdogStateLabel: string | null;
  /** The root watchdog's status jsonb (scripts/wsl_cache_watchdog.sh):
   *  its own mem snapshot, high/low pct, lifetime reclaim totals, last
   *  error — the watchdog strip's detail source. */
  watchdog: Record<string, unknown> | null;
}

export interface ComputerHealthResponse {
  success: true;
  host: string;
  /** The queried slice: "intraday" (per-pass samples) or "archive" (the
   *  maintainer's daily aggregates). */
  mode: "intraday" | "archive";
  hours: number;
  since?: string;
  truncated?: boolean;
  /** Oldest first — the LAST element is the current state. */
  samples: ComputerSample[];
}

/** The host's hardware trend (GET /api/monitor/computer). `mode` picks
 *  the slice: "intraday" (default — a LIVE series, a new sample lands
 *  every ~60s pass) or "archive" (the maintainer's daily aggregates — a
 *  fixed 92d look-back, `hours`/`since` ignored). A LIVE series fetches
 *  plain, NOT fetchJson: the shared cache's 10-min TTL would freeze the
 *  tab. */
export async function fetchComputerHealth(
  host = "wsl",
  hours = 24,
  since?: string,
  mode: "intraday" | "archive" = "intraday",
): Promise<ComputerHealthResponse> {
  const qs = new URLSearchParams({ host, mode });
  // `since` REPLACES `hours` on the wire — the two never ride together
  // (and the archive slice ignores both server-side).
  if (mode === "intraday") {
    if (since != null) {
      qs.set("since", since);
    } else {
      qs.set("hours", String(hours));
    }
  }
  const res = await fetch(`/api/monitor/computer?${qs.toString()}`);
  if (!res.ok) {
    throw new Error(`computer health failed: HTTP ${res.status}`);
  }
  return (await res.json()) as ComputerHealthResponse;
}

/** One run's log (GET /api/monitor/stream/runs/log): the tail of
 * logs/<date>/<service>.log — the ONE file _common/log_setup wrote for
 * that service that day. `file` is relative to the repo root; found=false
 * carries the file names that were tried (the service file plus the
 * legacy per-component candidates), none of which existed. */
export interface RunLog {
  service: string;
  date: string;
  component: string | null;
  file: string | null;
  candidates: string[];
  found: boolean;
  content: string;
  truncated: boolean;
  totalLines: number;
  sizeBytes: number;
}

/** Fetch ONE run's component log tail. A plain fetch, NOT fetchJson: a
 * live file read — a cached tail would miss lines written after the
 * cache filled. */
export async function fetchRunLog(
  service: string,
  date: string,
  tail = 2000,
): Promise<RunLog> {
  const qs = new URLSearchParams({ service, date, tail: String(tail) });
  const res = await fetch(`/api/monitor/stream/runs/log?${qs.toString()}`);
  if (!res.ok) {
    throw new Error(`run log failed: HTTP ${res.status}`);
  }
  return (await res.json()) as RunLog;
}

// ---------------------------------------------------------------------------
// Forced health check — POST /api/monitor/health-check
// ---------------------------------------------------------------------------

/** Result of the forced `python -m database.monitoring` health check.
 * `success` = the check process ran at all; `healthy` = its exit-code
 * verdict (0 = no alerts). `lines` carries the [ok] / [ALERT] output. */
export interface HealthCheckResponse {
  success: boolean;
  healthy: boolean;
  alreadyRunning: boolean;
  exitCode: number;
  lines: string[];
  stderrTail: string;
}

/** Force-trigger the point-in-time health check (replica sync + slot WAL
 * retention + pg_wal dir size + stream liveness) and resolve with its
 * verdict lines. A raw fetch, NOT fetchJson — this POST mutates nothing
 * in the DB but must never be served from (or written into) the client
 * cache; it's an on-demand probe. Deduped server-side by process-id-tag:
 * a concurrent click resolves immediately with alreadyRunning. */
export async function runHealthCheck(): Promise<HealthCheckResponse> {
  const res = await fetch("/api/monitor/health-check", { method: "POST" });
  if (!res.ok) {
    throw new Error(`health-check failed: HTTP ${res.status}`);
  }
  return (await res.json()) as HealthCheckResponse;
}

// ---------------------------------------------------------------------------
// Start the always-on resident processes — POST /api/monitor/stream-always
// ---------------------------------------------------------------------------

/** Result of the always-stream starter: `success` = the monitor area's
 *  ensure-up pass ran (every desired-running-but-down resident gets an
 *  explicit start; idempotent over a healthy fleet — recurring
 *  supervision stays the watchdog's every ~60s plus the maintainer's
 *  daily 07:00 China-time pass). Real liveness is the heartbeat table
 *  the page already polls: first beats within ~60s. */
export interface StreamAlwaysResponse {
  success: boolean;
  message: string;
}

/** Bring the always-on resident processes up: POST /api/monitor/stream-always
 *  proxies to the monitor area's idempotent ensure-up (every
 *  desired-running-but-down resident gets an explicit start; over a
 *  healthy fleet a no-op). When the monitor area itself is down the API
 *  bootstraps the dead fleet first (wake WSL → boot hook → fleet
 *  starter), so the call can take up to a few minutes before it
 *  resolves; the page's spinner covers the wait. Error responses carry
 *  the route's real failure description — surfaced verbatim, not as a
 *  bare status line. A raw fetch, NOT fetchJson: this POST touches the
 *  resident fleet and must never be served from (or written into) the
 *  client cache. Idempotent end to end (fleet starter pgrep-guard,
 *  services' max_parallel guard, ensure-up no-op over a healthy fleet),
 *  so a redundant click is harmless. */
export async function startStreamAlways(): Promise<StreamAlwaysResponse> {
  const res = await fetch("/api/monitor/stream-always", { method: "POST" });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { message?: string };
      if (body?.message) detail = body.message;
    } catch {
      // non-JSON error body — the status line is the message
    }
    throw new Error(`stream-always failed: ${detail}`);
  }
  return (await res.json()) as StreamAlwaysResponse;
}

// ---------------------------------------------------------------------------
// The downward command mailbox — POST /api/monitor/fleet/command
// (2026-11-21 control unification Phase 4)
// ---------------------------------------------------------------------------

/** The downward signal labels (static.label_dim domain service_command:
 *  0 flush_now | 1 pause | 2 resume) — the wire contract both the API
 *  route and the area servers validate. */
export type ServiceCommandLabel = "flush_now" | "pause" | "resume";

/** The enqueue verdict: `message` names when the child acts (it claims
 *  the command within ~5s and holds/releases at its next safe
 *  checkpoint). */
export interface ServiceCommandResponse {
  success: true;
  service: string;
  command: string;
  enqueued: boolean;
  message: string;
}

/** Send ONE downward signal to ONE running child: the API routes it to
 *  the OWNING area server's mailbox enqueue face; the child's heartbeat
 *  thread claims + consumes it atomically (~5s) and acts at its next
 *  safe checkpoint. A 409 carries the class gate's refusal verbatim
 *  (a PAUSE for a not-pausable / gpu-class service) — surfaced as the
 *  thrown Error's message. A raw fetch, NOT fetchJson: a control POST
 *  must never be served from (or written into) the client cache. */
export async function sendServiceCommand(
  service: string,
  command: ServiceCommandLabel,
): Promise<ServiceCommandResponse> {
  const res = await fetch("/api/monitor/fleet/command", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ service, command }),
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { error?: string };
      if (body?.error) detail = body.error;
    } catch {
      // non-JSON error body — the status line is the message
    }
    throw new Error(`command ${command} refused for ${service}: ${detail}`);
  }
  return (await res.json()) as ServiceCommandResponse;
}

// ---------------------------------------------------------------------------
// Manual pipeline-process run — POST /api/monitor/stream/run + guard
// ---------------------------------------------------------------------------

/** The freq auto-skip evaluation behind the Run dialog: the service's
 *  service_config freq vs its last successful exit (monitor.service_audit
 *  is_normal_exit). skipRule "within" = skip while last success < periodMs;
 *  "any_success" = skip after any success ever (once); "never" = no
 *  auto-skip (resident (freq null) / occasionally / on_demand). */
export interface ServiceRunGuard {
  service: string;
  freq: string | null;
  skipRule: "within" | "any_success" | "never";
  periodMs: number | null;
  lastSuccessAt: string | null;
  lastSuccessAgeS: number | null;
  wouldSkip: boolean;
}

/** One cross-service parallel violation: `running` is the live service,
 *  `owner` the config that blocked the pair (the candidate or the running
 *  service), `list` / `entry` the blocking list and its matched entry
 *  ("" = that owner's included whitelist is active and the other side is
 *  not listed). */
export interface ParallelConflict {
  running: string;
  owner: string;
  list: "included_parallel_services" | "excluded_parallel_services";
  entry: string;
}

/** The parallel-services guard preview (the candidate's two lists vs the
 *  live services, both directions). dbError set = the DB was unreachable
 *  and the check was skipped — allowed stays true, flagged. */
export interface ParallelGuard {
  service: string;
  includedParallelServices: string[];
  excludedParallelServices: string[];
  runningChecked: number;
  allowed: boolean;
  dbError: string | null;
  conflicts: ParallelConflict[];
}

export interface ServiceRunGuardResponse extends ServiceRunGuard {
  success: true;
  parallel: ParallelGuard;
}

/** Process-id-tag of a UI-triggered service run — must match the
 * server-side tag format so status polling hits the same registry key. */
export function serviceRunTag(service: string): string {
  return `service-run:${service}`;
}

/** The freq auto-skip + parallel-services evaluation for ONE service —
 *  the Run dialog's preview (would it be skipped or refused right now?).
 *  A plain fetch, NOT fetchJson: a cached verdict would mislead the
 *  confirm dialog. */
export async function fetchServiceRunGuard(
  service: string,
): Promise<ServiceRunGuardResponse> {
  const res = await fetch(
    `/api/monitor/stream/run/guard?service=${encodeURIComponent(service)}`,
  );
  if (!res.ok) {
    throw new Error(`run guard failed: HTTP ${res.status}`);
  }
  const json = (await res.json()) as ServiceRunGuardResponse;
  return json;
}

/** Result of POST /api/monitor/stream/run. started=false + skipped=true =
 * the freq guard auto-skipped (last success inside the freq period);
 * started=false + blocked=true = the parallel-services guard refused
 * (conflict with a live service — force does not bypass it);
 * started=true + alreadyRunning=true = a run of the SAME service is
 * already in flight from this API (dedupe path). */
export interface ServiceRunResponse extends Partial<ServiceRunGuard> {
  success: boolean;
  started: boolean;
  skipped?: boolean;
  blocked?: boolean;
  parallel?: ParallelGuard;
  alreadyRunning?: boolean;
  force?: boolean;
  message: string;
}

// ---------------------------------------------------------------------------
// Maintainer schedule, last-run progress & queue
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
  /** The job's cadence (the service_config freq vocabulary) — daily, or
   *  weekly for the Saturday gates; the merged schedule panel's
   *  frequency-filter key alongside the board tasks' freq. */
  freq: string;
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

export interface MaintainerJobsApiResponse {
  success: true;
  generatedAt: string;
  jobs: MaintainerJobScheduleStatus[];
  queue: MaintainerQueueSnapshot;
}

export async function fetchMaintainerJobs(): Promise<MaintainerJobsApiResponse> {
  const res = await fetch("/api/monitor/maintainer/jobs");
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { error?: string };
      if (body?.error) detail = body.error;
    } catch {
      // keep status text
    }
    throw new Error(`maintainer jobs failed: ${detail}`);
  }
  return (await res.json()) as MaintainerJobsApiResponse;
}

/** One stage-completeness item's verdict (the maintainer's
 *  StageGapOutcome): missing DATES (the expected session wholly
 *  absent) + missing CODES (under the 0.9 partial-load ratio, or a
 *  per-code frontier lag past the 1-day stagger slack). */
export interface MaintainerStageGapOutcome {
  item: string;
  stage: string;
  tier: string;
  state: "complete" | "gaps" | "check_failed";
  missing_dates: number;
  missing_codes: number;
  sample: Array<{
    date: string | null;
    code: string | null;
    detail: string | null;
  }>;
  notes: string | null;
}

/** The stage data-completeness reading (the nightly chain's run-order
 *  face): the stage gates' data phase / the daily check / a manual
 *  check persisted it; the merged panel shows it beside progress. */
export interface MaintainerStageCompleteness {
  present: boolean;
  checkedAt: string | null;
  totalGapItems: number;
  outcomes: MaintainerStageGapOutcome[];
}

/** The persisted reading — GET /api/monitor/maintainer/stage-completeness. */
export async function fetchStageCompleteness(): Promise<MaintainerStageCompleteness> {
  const res = await fetch("/api/monitor/maintainer/stage-completeness");
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { error?: string };
      if (body?.error) detail = body.error;
    } catch {
      // keep status text
    }
    throw new Error(`stage completeness failed: ${detail}`);
  }
  const body = (await res.json()) as MaintainerStageCompleteness & {
    checked_at: string | null;
    total_gap_items: number;
  };
  return {
    present: body.present,
    checkedAt: body.checked_at,
    totalGapItems: body.total_gap_items,
    outcomes: body.outcomes,
  };
}

/** Re-read every stage's gap views live — POST
 *  /api/monitor/maintainer/stage-completeness/check (bounded by the
 *  reader's own statement timeout + budget; can take minutes). */
export async function checkStageCompleteness(): Promise<MaintainerStageCompleteness> {
  const res = await fetch("/api/monitor/maintainer/stage-completeness/check", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: "{}",
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const body = (await res.json()) as { error?: string };
      if (body?.error) detail = body.error;
    } catch {
      // keep status text
    }
    throw new Error(`stage completeness check failed: ${detail}`);
  }
  const body = (await res.json()) as MaintainerStageCompleteness & {
    checked_at: string | null;
    total_gap_items: number;
  };
  return {
    present: body.present,
    checkedAt: body.checked_at,
    totalGapItems: body.total_gap_items,
    outcomes: body.outcomes,
  };
}

export async function runMaintainerJob(
  name: string,
  body?: { force?: boolean; tiers?: string[]; gates?: boolean },
): Promise<{ success: true; generatedAt: string; result: MaintainerJobResult }> {
  const res = await fetch(
    `/api/monitor/maintainer/jobs/${encodeURIComponent(name)}/run`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body ?? {}),
    },
  );
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = (await res.json()) as { error?: string };
      if (errBody?.error) detail = errBody.error;
    } catch {
      // keep status text
    }
    throw new Error(`run ${name} failed: ${detail}`);
  }
  return (await res.json()) as {
    success: true;
    generatedAt: string;
    result: MaintainerJobResult;
  };
}

/** Trigger one manual run of `python -m <service> [args...]` (fire-and-
 *  forget — the POST resolves at spawn time; heartbeat / service_audit
 *  carry the run from there). A raw fetch, NOT fetchJson: this POST
 *  spawns a process and must never be served from (or written into) the
 *  client cache. */
export async function runService(
  service: string,
  force: boolean,
  args: ReadonlyArray<string> = [],
): Promise<ServiceRunResponse> {
  const res = await fetch("/api/monitor/stream/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ service, force, args }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { error?: string } | null;
    throw new Error(body?.error ?? `service run failed: HTTP ${res.status}`);
  }
  return (await res.json()) as ServiceRunResponse;
}

// ---------------------------------------------------------------------------
//  Orchestration tier run — POST /api/monitor/orchestration/run
// ---------------------------------------------------------------------------

/** Result of POST /api/monitor/orchestration/run. alreadyRunning=true =
 *  a run of the SAME tier is already in flight from this API (dedupe
 *  path). */
export interface OrchestrationRunResponse {
  success: boolean;
  started: boolean;
  alreadyRunning?: boolean;
  tier: string;
  message: string;
}

/** Spawn ONE orchestration tier's whole step list — the monitor area's
 *  serial tier runner over scripts/orchestration/<file> (fire-and-forget;
 *  the tier's steps heartbeat onto Pipeline processes as they start; the
 *  maintainer's nightly chain drives the same runner at 21:00 China
 *  time on trading days). Raw fetch, same no-cache rule as runService. */
export async function runOrchestrationTier(
  file: string,
): Promise<OrchestrationRunResponse> {
  const res = await fetch("/api/monitor/orchestration/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ file }),
  });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { error?: string } | null;
    throw new Error(body?.error ?? `orchestration run failed: HTTP ${res.status}`);
  }
  return (await res.json()) as OrchestrationRunResponse;
}

// ---------------------------------------------------------------------------
// External resources — monitor.external_resource_stats + audit drill-down
// ---------------------------------------------------------------------------

/** One (service, status_code, date) aggregate of the external request
 * audit, as computed by python -m database.external_resource_stats. */
export interface ExtResourceStatEntry {
  service: string;
  /** Raw HTTP status of the final attempt; null = no response at all
   * (transport error / timeout). */
  statusCode: number | null;
  date: string;
  requestCount: number;
  failedCount: number;
  avgDurationMs: number | null;
  maxDurationMs: number | null;
}

export interface ExtResourceStatsResponse {
  success: true;
  generatedAt: string;
  /** Newest computed_at in the window — when the stats runner last refreshed. */
  computedAt: string | null;
  /** Distinct sorted dates present in the window (trend x axis). */
  dates: string[];
  /** Distinct sorted services present in the window (trend series). */
  services: string[];
  rows: ExtResourceStatEntry[];
}

/** The whole trailing window of the per-day aggregates — small by
 * construction (days × services × statuses), pivoted client-side into
 * the trend chart + the per-date breakdown. */
export function fetchExtResourceStats(days = 30): Promise<ExtResourceStatsResponse> {
  return fetchJson<ExtResourceStatsResponse>(
    `/api/monitor/ext-resources/stats?days=${days}`,
  );
}

// --- stats refresh (the rerun button) --------------------------------------

/** Process-id-tag of the stats-refresh run — must match the server-side
 *  constant so status polling hits the same registry key. */
export const EXT_RESOURCE_STATS_TAG = "monitor:ext-res-stats";

/** Response of POST /api/monitor/ext-resources/refresh. */
export interface ExtResourceStatsRefreshResponse {
  /** True iff the run was started AND exited with code 0. */
  success: boolean;
  /** True when NO run was started because one is already in flight
   *  (same process-id-tag — dedupe path). */
  alreadyRunning: boolean;
  exitCode: number;
  /** Dates the run re-aggregated (null = unparseable; 0 = already
   *  current, nothing stale). */
  rebuiltDates: number | null;
  /** Tail of the Python stderr (diagnostics). */
  stderrTail: string;
}

/** Trigger one incremental re-run of python -m
 *  database.external_resource_stats and resolve when it exits. Never
 *  throws; failures surface as `{ success: false, stderrTail }`. */
export async function runExtResourceStatsRefresh(): Promise<ExtResourceStatsRefreshResponse> {
  const fail = (stderrTail: string): ExtResourceStatsRefreshResponse => ({
    success: false,
    alreadyRunning: false,
    exitCode: -1,
    rebuiltDates: null,
    stderrTail,
  });
  try {
    const res = await fetch("/api/monitor/ext-resources/refresh", {
      method: "POST",
    });
    if (!res.ok) return fail(`HTTP ${res.status}`);
    return (await res.json()) as ExtResourceStatsRefreshResponse;
  } catch (e) {
    return fail(String(e));
  }
}

/** Running-state of the stats refresh — polled on mount so a page
 *  refresh mid-run restores the button's spinner. Deliberately BYPASSES
 *  the response cache (plain fetch): a live liveness poll. */
export async function fetchExtResourceStatsRefreshRunning(): Promise<boolean> {
  try {
    const res = await fetch(
      `/api/monitor/ext-resources/refresh/status?process_id_tag=${encodeURIComponent(EXT_RESOURCE_STATS_TAG)}`,
    );
    if (!res.ok) return false;
    const json = (await res.json()) as { running?: boolean };
    return json.running ?? false;
  } catch {
    return false;
  }
}

/** One raw external-request audit row (resource_type / sub_type arrive
 * decoded: http|llm and the host-family / provider label). */
export interface ExtResourceAuditEntry {
  id: string;
  resourceType: string | null;
  subType: string | null;
  url: string;
  statusCode: number | null;
  isFailed: boolean;
  failureReason: string | null;
  durationMs: number | null;
  createdAt: string;
}

export interface ExtResourceAuditResponse {
  success: true;
  service: string;
  date: string;
  entries: ExtResourceAuditEntry[];
}

/** Raw audit rows behind ONE (service, date) bucket. statusCode selects
 * the bucket: a number narrows to that HTTP status, null to the
 * no-response (transport error) bucket, "all" returns every status. */
export function fetchExtResourceAudit(
  service: string,
  date: string,
  statusCode: number | null | "all",
  limit = 100,
): Promise<ExtResourceAuditEntry[]> {
  const status =
    statusCode === "all" ? "" : statusCode === null ? "none" : String(statusCode);
  const params = new URLSearchParams({
    service,
    date,
    limit: String(limit),
  });
  if (status !== "") params.set("status", status);
  return fetchJson<ExtResourceAuditResponse>(
    `/api/monitor/ext-resources/audit?${params.toString()}`,
  ).then((r) => r.entries);
}

/** One per-(service, request_type) pacing / anti-bot config row — the
 *  sleep cooldown, jitter, poll cadence, retries / backoff, timeouts and
 *  toggles a service's request type runs with (resourceType arrives
 *  decoded: http|llm). Source of record is the static JSON config tree
 *  (database/sql/monitoring/static/external_request_config/, one file
 *  per service). */
export interface ExtRequestConfigEntry {
  service: string;
  requestType: string;
  resourceType: string | null;
  sleepSec: number | null;
  sleepJitter: number | null;
  pollIntervalSec: number | null;
  maxRetries: number | null;
  retryBackoffSec: number | null;
  timeoutConnectSec: number | null;
  timeoutReadSec: number | null;
  rotateBrowserProfile: boolean;
  addRandomParam: boolean;
  enableHostTracking: boolean;
  hostBlockCooldownSec: number | null;
  /** Playwright flows' post-navigation settle wait (null = the flow keeps
   *  its own behavior). */
  settleSleepSec: number | null;
  /** The row's endpoint inventory {role: url} (null = none). */
  urls: Record<string, string> | null;
  notes: string | null;
  sourceRef: string;
}

export interface ExtRequestConfigsResponse {
  success: true;
  generatedAt: string;
  /** Per-service config rows (services with their own file in the
   *  static JSON tree). */
  rows: ExtRequestConfigEntry[];
  /** The default.json fallback rows (repo-wide 60s anti-bot cooldown)
   *  for services without their own file — service is the pseudo-name
   *  "default"; use these verbatim for any service missing from rows. */
  defaultRows: ExtRequestConfigEntry[];
}

/** The whole external-request config inventory — one row per request type
 *  per service (a service can issue several request kinds with different
 *  cadences), plus the default fallback rows — fetched whole once by the
 *  External Resources tab. */
export function fetchExtResourceConfigs(): Promise<ExtRequestConfigsResponse> {
  return fetchJson<ExtRequestConfigsResponse>(
    `/api/monitor/ext-resources/configs`,
  );
}

// ---------------------------------------------------------------------------
// Source data audit — monitor.src_data_audit
// ---------------------------------------------------------------------------

/** One source-data coverage row: how many days of raw source data the
 *  member has and its first date (the build-time audit snapshot written
 *  by the classification + ETF builds for etf / index / stock and by
 *  builds.text for news / ai_daily; srcType is the decoded src_type
 *  label — WHICH dataset the row covers). lastDate is NOT the snapshot —
 *  the API re-derives it per member from the source tables at query
 *  time, so it moves on every refresh without waiting for a build.
 *  board arrives decoded (MAIN | STAR | GEM | BSE, stock rows only);
 *  exchange / board are null for the news + ai_daily rows, whose name is
 *  the row's own (security names come from sec_classification). */
export interface SrcDataAuditEntry {
  srcType: string;
  code: string;
  name: string | null;
  exchange: string | null;
  board: string | null;
  nDays: number;
  firstDate: string | null;
  lastDate: string | null;
  updatedAt: string;
}

export interface SrcDataAuditResponse {
  success: true;
  generatedAt: string;
  /** Total rows per src_type, unfiltered — the header's counts. */
  counts: Record<string, number>;
  rows: SrcDataAuditEntry[];
}

/** The source-data coverage audit, filtered server-side: srcType narrows
 *  to one dataset ("all" = every type), q matches code substring or
 *  display name. Ordered src_type, code. */
export function fetchSrcDataAudit(
  srcType: string,
  q = "",
  limit = 20000,
): Promise<SrcDataAuditResponse> {
  const params = new URLSearchParams({
    src_type: srcType,
    q,
    limit: String(limit),
  });
  return fetchJson<SrcDataAuditResponse>(
    `/api/monitor/src-data-audit?${params.toString()}`,
  );
}

// ---------------------------------------------------------------------------
//  AI usage (the AI tab) — llm.llm_requests aggregates
// ---------------------------------------------------------------------------

/** One (service, model, GMT date) aggregate of the source LLM request
 *  log — the AI tab's usage audit row. */
export interface AiUsageEntry {
  service: string;
  /** The chat model when the request recorded one (null = none / a
   *  web-search POST without a model). */
  model: string | null;
  /** GMT operational day (Beijing 08:00 boundary). */
  date: string;
  requestCount: number;
  failedCount: number;
  inputTokens: number;
  outputTokens: number;
  totalTokens: number;
  avgDurationMs: number | null;
  maxDurationMs: number | null;
}

export interface AiUsageResponse {
  success: true;
  generatedAt: string;
  /** Distinct sorted dates present in the window (trend x axis). */
  dates: string[];
  /** Distinct sorted services present in the window (trend series). */
  services: string[];
  rows: AiUsageEntry[];
}

/** The trailing window of LLM-request aggregates, one row per
 *  (service, model, date) — small by construction, pivoted client-side
 *  into the trend chart + the per-date breakdown. Plain no-store fetch
 *  (NOT fetchJson): this is LIVE audit state over the request log — the
 *  point of the tab is "what did we ask just now", so a 10-min-TTL cache
 *  entry would serve a stale window. (The deep-agent runs half of the AI
 *  tab reads the run-lifecycle endpoints under /api/ai directly —
 *  fetchSummaryRuns / fetchActiveSummaryRuns in api-client/aiSummary.) */
export async function fetchAiUsage(days = 30): Promise<AiUsageResponse> {
  const res = await fetch(`/api/monitor/ai/usage?days=${days}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`ai usage fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as AiUsageResponse;
}

// ---------------------------------------------------------------------------
// AI knowledge-graph queries — llm.kg_queries chains (the AI tab)
// ---------------------------------------------------------------------------

/** One logged kg_search CHAIN from llm.kg_queries: the exact query
 * text, its namespace, the chain id (uuid hex, one per successful
 * search), the chain's edge count (each row's depth is its edge's
 * 0-based ordinal, so minDepth is always 0), the entity-description
 * hash the chain is valid under, and when it was logged. */
export interface AiKgQueryEntry {
  query: string;
  /** kg_namespace codes (same vocabulary as llm.kg_entities): 0 DB
   *  semantics, 1 prompts. */
  namespace: number;
  chainId: string;
  edgeCount: number;
  minDepth: number;
  maxDepth: number;
  entityHash: string;
  loggedAt: string;
}

export interface AiKgQueriesResponse {
  success: true;
  generatedAt: string;
  rows: AiKgQueryEntry[];
}

/** The deep agents' kg_search chain cache / log, newest chains first —
 * what the agents asked the knowledge graphs and which chain each ask
 * resolved to. Plain no-store fetch (NOT fetchJson): live audit state
 * over the search log, same freshness rule as fetchAiUsage. */
export async function fetchAiKgQueries(
  limit = 50,
): Promise<AiKgQueriesResponse> {
  const res = await fetch(`/api/monitor/ai/kg-queries?limit=${limit}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`ai kg-queries fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as AiKgQueriesResponse;
}

/** One logged kg_search chain drawn as a subgraph — the chain's edges
 * (depth order, resolved against the LIVE graph, so purged edges drop
 * out) plus the member entities as the node set. Shapes mirror the
 * config client's KgEntity / KgEdge so the Knowledge Graph tab's
 * option builder renders it unchanged. Plain no-store fetch (NOT
 * fetchJson): live runtime state, same freshness rule as
 * fetchAiKgQueries above. */
export interface AiKgChainResponse {
  success: true;
  generatedAt: string;
  namespace: number;
  chainId: string;
  entities: Array<{
    entityId: number;
    name: string;
    entityType: string;
    description: string | null;
    tags: string[];
  }>;
  edges: Array<{
    edgeId: number;
    relation: string;
    subRelation: string | null;
    weight: number | null;
    members: Array<{
      entityId: number;
      name: string | null;
      entityType: string | null;
    }>;
  }>;
}

/** The subgraph of ONE kg_search chain (the AI tab's expandable rows). */
export async function fetchAiKgChain(
  namespace: number,
  chainId: string,
): Promise<AiKgChainResponse> {
  const res = await fetch(
    `/api/monitor/ai/kg-chain?namespace=${namespace}&chain_id=${encodeURIComponent(chainId)}`,
    { cache: "no-store" },
  );
  if (!res.ok) {
    throw new Error(`ai kg-chain fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as AiKgChainResponse;
}

// ---------------------------------------------------------------------------
//  DB workload audit (the DB tab) — monitor.db_table_audit /
//  monitor.db_table_alert / monitor.db_health
// ---------------------------------------------------------------------------

/** Which store the DB tab's workload endpoints read: live = the per-pass
 *  audit table's trailing window (hours) vs archive = the computed daily
 *  rollup table's LIFETIME aggregate per table (no window — the archive
 *  IS the retention). */
export type DbAuditSource = "live" | "archive";

/** One table's LATEST workload audit row: the write side from the
 *  primary (write_rate + the write-heavy flag) and the read side from
 *  the replica (where the API reads). Rows are ACTIVITY-SPARSE — a
 *  table with no row in the window is idle, so writeCheckedAt /
 *  readCheckedAt read as "last active pass". For a partitioned table
 *  the row is the FAMILY aggregate (rates and deltas summed over its
 *  live partitions, flag the max family severity) — the partitions
 *  themselves come from fetchDbPartitions on expand. In archive mode
 *  (source=archive) the row is the table's LIFETIME aggregate over the
 *  daily rollup table instead: ins/upd/del are lifetime day-sum totals,
 *  writeRate/readRate lifetime peaks, nLiveTup/nDeadTup/sizeBytes the
 *  latest archived day's end-of-day snapshots, and the stamps the most
 *  recent active day (windowS always null). */
export interface DbTableEntry {
  schema: string;
  table: string;
  writeCheckedAt: string | null;
  windowS: number | null;
  /** (ins+upd+del) rows/s over the window — the write-heavy metric. */
  writeRate: number | null;
  insRows: number | null;
  updRows: number | null;
  delRows: number | null;
  readCheckedAt: string | null;
  /** scans/s (replica side when the API read it, else the primary's
   *  own read rate; null = no audited read activity). */
  readRate: number | null;
  nLiveTup: number | null;
  nDeadTup: number | null;
  sizeBytes: number | null;
  /** db_write_flag code: 0 ok | 1 amber | 2 red; null = not evaluated. */
  writeFlag: number | null;
  writeFlagLabel: string | null;
  /** Live partition children of this table (0 = not partitioned) —
   *  the expand affordance; null on fetchDbPartitions rows. */
  partitionCount: number | null;
}

/** The workload table's ordering — workload = combined write+read rate
 *  (heaviest first), recent = the later last-active stamp (newest first). */
export type DbTableOrder = "workload" | "recent";

export interface DbTablesResponse {
  success: true;
  generatedAt: string;
  hours: number;
  order: string;
  source: DbAuditSource;
  rows: DbTableEntry[];
}

/** One point of the per-table workload trend — LIVE mode: one active
 *  pass of one table on the primary (idle gaps have no points);
 *  ARCHIVE mode: one GMT operational day of the daily rollup (at = the
 *  day's last active stamp, date = the GMT day itself — browser-local
 *  dates of at can skew a day off the archive's UTC-day grain). */
export interface DbTrendPoint {
  at: string;
  date: string | null;
  windowS: number | null;
  writeRate: number | null;
  readRate: number | null;
  insRows: number | null;
  updRows: number | null;
  delRows: number | null;
  writeFlag: number | null;
}

export interface DbTrendResponse {
  success: true;
  generatedAt: string;
  schema: string;
  table: string;
  hours: number;
  source: DbAuditSource;
  /** true = points are the partition-family aggregate of a partitioned
   *  parent (false = a plain table's / a partition's own rows). */
  family: boolean;
  points: DbTrendPoint[];
}

/** One write_flag STATE TRANSITION from the alert trail: raise /
 *  downgrade / clear, with the tripping rate vs the threshold in
 *  effect (severity 0 ok = a clear). */
export interface DbAlertEntry {
  id: number;
  raisedAt: string;
  schema: string;
  table: string;
  severity: number;
  severityLabel: string;
  writeRate: number;
  thresholdRate: number;
  windowS: number;
  message: string;
}

export interface DbAlertsResponse {
  success: true;
  generatedAt: string;
  rows: DbAlertEntry[];
}

/** One family's slice of the alert trail (the by-top-table aggregate's
 *  row expansion): the given name resolves to its family root and the
 *  rows are exactly the transitions that aggregate counted (dropped
 *  partitions included), newest first over the trailing window. */
export interface DbAlertsFamilyResponse extends DbAlertsResponse {
  /** The requested family name (root or member), echoed. */
  schema: string;
  table: string;
  /** The trailing window the rows span (0 = the full retained trail). */
  hours: number;
}

/** The trail's per-TOP-table aggregate: every alert row (written per
 *  table — per partition when a partitioned family trips) rolled up to
 *  its family root over the trailing window — transition count, distinct
 *  alerting tables, the worst severity reached, the peak tripping rate
 *  with the strictest threshold line involved, and the latest
 *  transition. */
export interface DbAlertTopEntry {
  /** The family root (the top table itself when it is not a partition). */
  schema: string;
  table: string;
  /** Alert trail rows rolled into the family (raises + downgrades + clears). */
  alertCount: number;
  /** Distinct audited tables (partitions + the top itself) that alerted. */
  tableCount: number;
  /** Worst db_write_flag code reached in the window (0 ok = clears only). */
  maxSeverity: number;
  maxSeverityLabel: string;
  peakRate: number;
  peakThresholdRate: number;
  lastRaisedAt: string;
}

export interface DbAlertsTopResponse {
  success: true;
  generatedAt: string;
  hours: number;
  rows: DbAlertTopEntry[];
}

/** The LATEST monitor.db_health row of one Postgres instance (the 60s
 *  sampler — the DB tab's instance vitals panel). */
export interface DbInstanceVitals {
  instance: number;
  instanceLabel: string;
  checkedAt: string;
  healthy: boolean;
  connectMs: number | null;
  error: string | null;
  uptimeS: number | null;
  activeConnections: number | null;
  dbSizeBytes: number | null;
  cacheHitRatio: number | null;
  replicationState: number | null;
  replicationStateLabel: string | null;
  replayBacklogBytes: number | null;
  /** PG's replay-lag estimate in ms — populated on the PRIMARY row only
   *  (replica-side time measures are idle-unsafe and banned). */
  replayLagMs: number | null;
  walDirBytes: number | null;
  cpuPct: number | null;
  memPct: number | null;
}

export interface DbInstanceTrendPoint {
  instance: number;
  at: string;
  activeConnections: number | null;
  cacheHitRatio: number | null;
  replayBacklogBytes: number | null;
  replayLagMs: number | null;
}

export interface DbInstancesResponse {
  success: true;
  generatedAt: string;
  latest: DbInstanceVitals[];
  trend: DbInstanceTrendPoint[];
}

/** The DB tab's per-table workload panel — LATEST audit row per MAIN
 *  table (partition families folded into their parent row) over a
 *  trailing window (activity-sparse), ordered server-side by the given
 *  key (workload | recent) before the limit. live hours=0 = the full
 *  retained history (no lower bound — the sampler's retention prunes
 *  the table), so tables idle in recent windows still show;
 *  source=archive swaps to the daily rollup table's LIFETIME aggregate
 *  per table (hours ignored on the wire, echoed 0). Plain no-store
 *  fetch: live audit state — the point of the tab is "what is hot right
 *  now". */
export async function fetchDbTables(
  hours = 24,
  limit = 500,
  order: DbTableOrder = "workload",
  source: DbAuditSource = "live",
): Promise<DbTablesResponse> {
  const res = await fetch(
    `/api/monitor/db/tables?hours=${hours}&order=${order}&limit=${limit}&source=${source}`,
    { cache: "no-store" },
  );
  if (!res.ok) {
    throw new Error(`db tables fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as DbTablesResponse;
}

export interface DbPartitionsResponse {
  success: true;
  generatedAt: string;
  schema: string;
  table: string;
  hours: number;
  source: DbAuditSource;
  rows: DbTableEntry[];
}

/** The live partitions of ONE partitioned parent (the lazy expansion
 *  behind a workload-panel family row) — every partition present, its
 *  audit metrics populated when it was active in the window (live
 *  hours=0 = full retained history; source=archive = the rollup
 *  table's LIFETIME aggregate per partition, hours ignored on the
 *  wire). Plain no-store fetch: live audit state. */
export async function fetchDbPartitions(
  schema: string,
  table: string,
  hours = 24,
  source: DbAuditSource = "live",
): Promise<DbPartitionsResponse> {
  const res = await fetch(
    `/api/monitor/db/partitions?schema=${encodeURIComponent(schema)}&table=${encodeURIComponent(table)}&hours=${hours}&source=${source}`,
    { cache: "no-store" },
  );
  if (!res.ok) {
    throw new Error(`db partitions fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as DbPartitionsResponse;
}

/** ONE table's write/read workload trend on the primary (the family
 *  workload trend chart inside an expanded family row of the workload
 *  table — the former page-level drill-down is retired; a partitioned
 *  parent returns its family aggregate — response.family; live hours=0 =
 *  the full retained history; source=archive = the rollup table's
 *  per-GMT-day series over the full archive history, each point stamped
 *  with its operational day — point.date). */
export async function fetchDbTableTrend(
  schema: string,
  table: string,
  hours = 6,
  source: DbAuditSource = "live",
): Promise<DbTrendResponse> {
  const res = await fetch(
    `/api/monitor/db/trend?schema=${encodeURIComponent(schema)}&table=${encodeURIComponent(table)}&hours=${hours}&source=${source}`,
    { cache: "no-store" },
  );
  if (!res.ok) {
    throw new Error(`db trend fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as DbTrendResponse;
}

/** The write-heavy alert trail — flag transitions, newest first. */
export async function fetchDbAlerts(limit = 50): Promise<DbAlertsResponse> {
  const res = await fetch(`/api/monitor/db/alerts?limit=${limit}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`db alerts fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as DbAlertsResponse;
}

/** The write-heavy alerts aggregated to the TOP table (partition families
 *  rolled into their family root) over a trailing window (hours=0 = the
 *  trail's full retained history), worst severity first. Plain no-store
 *  fetch: live alert trail. */
export async function fetchDbAlertsTop(
  hours = 24,
  limit = 50,
): Promise<DbAlertsTopResponse> {
  const res = await fetch(
    `/api/monitor/db/alerts/top?hours=${hours}&limit=${limit}`,
    { cache: "no-store" },
  );
  if (!res.ok) {
    throw new Error(`db alerts top fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as DbAlertsTopResponse;
}

/** ONE family's alert trail (the aggregate row's expansion — the family
 *  may be named by its root or any member partition). Plain no-store
 *  fetch: live alert trail. */
export async function fetchDbAlertsFamily(
  schema: string,
  table: string,
  hours = 24,
  limit = 200,
): Promise<DbAlertsFamilyResponse> {
  const res = await fetch(
    `/api/monitor/db/alerts?schema=${encodeURIComponent(schema)}&table=${encodeURIComponent(table)}&hours=${hours}&limit=${limit}`,
    { cache: "no-store" },
  );
  if (!res.ok) {
    throw new Error(`db alerts family fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as DbAlertsFamilyResponse;
}

/** One DISTINCT audited SQL statement: pg_stat_statements' normalized
 *  text (literals -> $n) with its sha256 identity and delta-accumulated
 *  call/time/row totals (cumulative since first seen — no window). */
export interface DbSqlEntry {
  /** sha256 hex of the normalized statement text — the identity. */
  sqlHash: string;
  sqlText: string;
  queryid: string | null;
  roles: string[];
  instances: string[];
  /** db_stmt_kind code: 0 read | 1 write | 99 other — the write-vs-read
   *  kind the sampler classified from the leading keyword. */
  stmtKind: number;
  stmtKindLabel: string;
  callCount: number;
  totalExecMs: number;
  avgExecMs: number;
  maxExecMs: number;
  rowsTotal: number;
  firstSeenAt: string;
  lastActiveAt: string;
}

export interface DbSqlResponse {
  success: true;
  generatedAt: string;
  order: string;
  /** The trailing active window applied to last_active_at (hours; 0 =
   *  archive — the audit's lifetime). The per-statement totals stay
   *  cumulative since first seen — the table's grain. */
  hours: number;
  rows: DbSqlEntry[];
}

/** The SQL audit rows, ordered by the given key (total_ms | calls |
 *  recent | avg_ms), optionally narrowed to a text substring or hash
 *  prefix and to statements ACTIVE within the trailing window (hours;
 *  0 = archive / lifetime). Plain no-store fetch — live audit state. */
export async function fetchDbSql(
  order = "total_ms",
  limit = 100,
  q = "",
  hours = 24,
): Promise<DbSqlResponse> {
  const res = await fetch(
    `/api/monitor/db/sql?order=${order}&limit=${limit}&q=${encodeURIComponent(q)}&hours=${hours}`,
    { cache: "no-store" },
  );
  if (!res.ok) {
    throw new Error(`db sql fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as DbSqlResponse;
}

/** The instance vitals panel: latest db_health row per instance + the
 *  trailing connections / cache-hit / backlog trend (hours=0 = archive:
 *  the full retained db_health history). */
export async function fetchDbInstances(
  hours = 24,
): Promise<DbInstancesResponse> {
  const res = await fetch(`/api/monitor/db/instances?hours=${hours}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`db instances fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as DbInstancesResponse;
}

// ---------------------------------------------------------------------------
// Orchestration arrangement board — what the maintainer arranged to run
// vs skip (the Orchestration page's three sections)
// ---------------------------------------------------------------------------

/** WHAT an arrangement verdict rests on (monitor.orchestration_task_state.
 *  basis — the label arrives already DECODED): calendar = the freq rule
 *  (the service declares no data pre-check); the rest are the nightly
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
  /** The service's role: fetch (a download), load (a build reading the
   *  downloaded csv), derive (analysis / strategy / a DB-only build). */
  kind?: "fetch" | "load" | "derive";
  /** The data table slices that were probed (a slice = the service's
   *  universe inside a shared table: an exchange, a code family). */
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
}

/** One board task — the shared shape of all three sections' rows (each
 *  expands into the per-service run trend off `service`). */
export interface OrchestrationBoardTask {
  service: string;
  tier: string;
  step: string;
  freq: string;
  priority: number;
  /** The arrangement verdict (monitor.orchestration_task_state — the
   *  Shanghai-calendar freq rule, or the data pre-check for a service
   *  that declares one; the state arrives already DECODED). */
  planState: "unknown" | "due" | "not_due";
  stateCode: number;
  /** The evidence behind the verdict (see OrchestrationBasis). */
  basis: OrchestrationBasis;
  /** Sessions the pre-check found absent (0 under the calendar rule). */
  missingCount: number;
  /** The pre-check's session lists (null under the calendar rule). */
  missingDetail: OrchestrationPreCheckDetail | null;
  /** The service's last successful exit — LIVE from the audit trail
   *  (monitor.service_audit), not the arrangement row's arrange-time
   *  snapshot, so the row aligns with its run trend. */
  lastSuccessAt: string | null;
  /** The LIVE next calendar boundary — recomputed at every board poll
   *  from the live last success + the service_config freq/start_time
   *  (the arranger's Shanghai-calendar rule, TS mirror), so a run that
   *  landed after the last arrangement pass still moves the window
   *  (NULL = no boundary: never succeeded / no own config / occasionally
   *  / on_demand / once). */
  dueAt: string | null;
  arrangedAt: string | null;
  successSinceArranged: boolean;
  /** The audit trail's newest NON-normal exit (null = none on record). */
  lastFailureAt: string | null;
  /** The task's newest audit outcome is a FAILURE — it stays in the
   *  to-run queue (Status column: failed) until a run exits normally. */
  failed: boolean;
  /** The nightly task engine's live evaluation (the maintainer's GET
   *  /task-plan?face=queue over the service_config dependent_prev_task
   *  graph, 2026-12-13): what the task WAITS ON and why it is not
   *  starting — read through the TO-RUN QUEUE's own rule, so a
   *  dependency whose persisting gap the arranger scheduled (cleared
   *  for the queue) counts as loaded. Absent when the maintainer is
   *  unreachable or the task is outside the nightly chain's graph. */
  taskPlan?: {
    /** running | ready | waiting | not_due | resident | not_daily */
    state: string;
    /** 0 daily download | 1 other daily / pass tier | 2 never started. */
    band: number;
    dependentPrevTask: string[];
    /** The dependencies whose data is not loaded yet. */
    waitingOn: string[];
    reason: string;
    /** A repair row — due on missing-data evidence: the arranger stored
     *  it at repair priority and the queue runs it first (2026-12-13). */
    missingData?: boolean;
    /** Every dependency the graph resolved for this task — the entries
     *  plus the tier `after` ordering, resolved into service names. */
    dependsOn?: string[];
    /** The arrangement row's next scheduled start (null = no
     *  boundary). */
    dueAt?: string | null;
  };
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
  /** Non-daily completeness join (nulls when the task has no row) — the
   *  queue's missing / attempts / next-check tooltip. */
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
   *  last 20 completed normal-exit runs finished within (null = no
   *  completed run on record). */
  p95RunS: number | null;
  /** The most recent completed run's duration in seconds (any exit —
   *  null = no completed run on record). */
  lastRunS: number | null;
  /** service_config cadence enrichment. */
  schedule: string | null;
  sourceRef: string | null;
  /** The tasks whose data must be loaded before this one starts — the
   *  service_config `dependent_prev_task` (the nightly task engine's
   *  dependency graph, 2026-12-13). Static from the config tree, shown
   *  on the expanded row whatever the maintainer's live verdict
   *  (`taskPlan`) says. */
  dependentPrevTask: string[];
  /** Why the task sits in its section: the queue — the pre-check reading
   *  that made it due (null when the calendar rule decided); no-need —
   *  what holds it (null in the running section). */
  reason: string | null;
}

export interface OrchestrationBoardResponse {
  success: true;
  generatedAt: string;
  running: OrchestrationBoardTask[];
  queue: OrchestrationBoardTask[];
  noNeed: OrchestrationBoardTask[];
}

export interface OrchestrationArrangeResponse extends OrchestrationBoardResponse {
  arranged: {
    tiers: number;
    services: number;
    due: number;
    notDue: number;
    notDueServices: string[];
    /** Services per basis label (calendar included) — how many verdicts
     *  the data pre-check decided, and what it found. */
    byBasis: Record<string, number>;
    /** Services whose pre-check probe errored — arranged due fail-open. */
    checkFailedServices: string[];
    /** Due on missing data — stored at repair priority (the queue runs
     *  them first; 2026-12-13). */
    repaired: string[];
    /** Gaps that persisted through a clean run — their due status is
     *  cleared until the next scheduled start (2026-12-13). */
    scheduled: string[];
  };
}

/** The arrangement board. Plain no-store fetch — the running section is
 *  a live-heartbeat join and the verdicts change with every arrange
 *  pass. */
export async function fetchOrchestrationBoard(): Promise<OrchestrationBoardResponse> {
  const res = await fetch("/api/monitor/orchestration/board", {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`orchestration board fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as OrchestrationBoardResponse;
}

/** One task of the nightly task engine's TASK PLAN (GET
 *  /api/monitor/orchestration/task-plan — the dependency graph over
 *  service_config dependent_prev_task, read through the to-run queue's
 *  own rule). */
export interface OrchestrationTaskPlanTask {
  service: string;
  tier: string;
  steps: string[];
  /** 0 daily download | 1 other daily / pass tier | 2 never started. */
  band: number;
  priority: number;
  /** The service_config dependent_prev_task entries, as written. */
  dependentPrevTask: string[];
  /** Every dependency the graph resolved — entries + the tier `after`
   *  ordering, resolved into service names. */
  dependsOn: string[];
  /** The arrangement row's next scheduled start (null = no boundary). */
  dueAt: string | null;
  /** A repair row — due on missing-data evidence (repair priority). */
  missingData: boolean;
  /** running | ready | waiting | not_due | resident | not_daily */
  state: string;
  /** The dependencies whose data is not loaded yet. */
  waitingOn: string[];
  reason: string;
}

/** The task plan (the queue face): every task of the daily chain and
 *  its dependency closure, in start order. */
export interface OrchestrationTaskPlan {
  success: true;
  generatedAt: string;
  tiers: string[];
  face: string;
  tasks: OrchestrationTaskPlanTask[];
}

/** The nightly task engine's live task plan, through the to-run
 *  queue's rule — the board row expansion's dependency-chain face
 *  (each node colored by its live state). */
export async function fetchOrchestrationTaskPlan(): Promise<OrchestrationTaskPlan> {
  const res = await fetch("/api/monitor/orchestration/task-plan", {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`orchestration task plan fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as OrchestrationTaskPlan;
}

/** One arrangement pass over every tier file NOW (the page's Arrange now
 *  action — the freq rule plus the data pre-check, what the nightly
 *  chain's per-tier arrange side applies), then the refreshed board. */
export async function arrangeOrchestration(): Promise<OrchestrationArrangeResponse> {
  const res = await fetch("/api/monitor/orchestration/arrange", {
    method: "POST",
  });
  if (!res.ok) {
    // The server's own message (an unreachable monitor area).
    const body = (await res.json().catch(() => null)) as { error?: string } | null;
    throw new Error(
      body?.error ?? `orchestration arrange failed (HTTP ${res.status})`,
    );
  }
  return (await res.json()) as OrchestrationArrangeResponse;
}

// ---------------------------------------------------------------------------
// Non-daily tasks — completeness checks + weekend backfill (the
// Orchestration page's actions)
// ---------------------------------------------------------------------------

export interface NonDailyEvaluateResponse {
  success: true;
  evaluated: number;
  complete: number;
  missing: number;
  checkFailed: number;
}

export interface NonDailyRerun {
  service: string;
  tier: string;
  module: string;
  args: string[];
  dryRun: boolean;
  submitted: boolean;
  exitCode: number | null;
  stateAfter: string | null;
  /** The spawn picked up an interrupted run (its chunk ledger keeps
   *  the done items); chunksDoneAtDrive = the done credit it starts
   *  from. An in-flight repair is NOT re-driven (submitted false). */
  resumed: boolean;
  chunksDoneAtDrive: number;
}

export interface NonDailyBackfillResponse {
  success: true;
  evaluated: number;
  missing: number;
  due: string[];
  reruns: NonDailyRerun[];
  detail: string;
}

/** One completeness check pass now (the page's Evaluate action; the
 *  verdicts upsert into monitor.non_daily_task_state). */
export async function evaluateNonDailyTasks(): Promise<NonDailyEvaluateResponse> {
  const res = await fetch("/api/monitor/non-daily/evaluate", {
    method: "POST",
  });
  if (!res.ok) {
    throw new Error(`non-daily evaluate failed (HTTP ${res.status})`);
  }
  return (await res.json()) as NonDailyEvaluateResponse;
}

/** The weekend backfill drive on demand (dryRun=true lists the due
 *  re-runs without submitting). Can run for minutes when it drives real
 *  re-runs — the caller surfaces a spinner. */
export async function backfillNonDailyTasks(
  dryRun: boolean,
): Promise<NonDailyBackfillResponse> {
  const res = await fetch("/api/monitor/non-daily/backfill", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dryRun }),
  });
  if (!res.ok) {
    throw new Error(`non-daily backfill failed (HTTP ${res.status})`);
  }
  return (await res.json()) as NonDailyBackfillResponse;
}

// ---------------------------------------------------------------------------
//  Cautions — the cross-service caution trail (monitor.caution_log):
//  service errors, AI-found suspicions, manual pending bugs; resolvable.
// ---------------------------------------------------------------------------

/** Caution source label (caution_source domain): service | ai | manual. */
export type CautionSource = "service" | "ai" | "manual";
/** Caution severity label (caution_severity domain): info | warning |
 *  error | critical — code order is semantic, best -> worst. */
export type CautionSeverity =
  | "info"
  | "warning"
  | "error"
  | "critical";
export type CautionState = "open" | "resolved" | "all";

/** One caution row: an OPEN row per issue per service (the dedupe
 *  contract — a recurrence bumps occurrenceCount / lastSeenAt;
 *  resolution stamps resolvedTimestamp, a recurrence re-raises fresh). */
export interface CautionEntry {
  id: number;
  service: string;
  source: number;
  sourceLabel: string;
  severity: number;
  severityLabel: string;
  title: string;
  detail: Record<string, unknown>;
  dedupeKey: string;
  occurrenceCount: number;
  isResolved: boolean;
  createdAt: string;
  lastSeenAt: string;
  resolvedTimestamp: string | null;
}

export interface CautionsResponse {
  success: true;
  generatedAt: string;
  state: CautionState;
  rows: CautionEntry[];
}

/** The caution trail, OPEN-first (open before resolved, worst severity
 *  first, most-recent-hit first). Plain no-store fetch (NOT fetchJson):
 *  live working-set state. `date` narrows to one caution day (the GMT
 *  day of first-seen): "today" (default) | "all" | "YYYY-MM-DD". */
export async function fetchCautions(
  state: CautionState = "open",
  source: CautionSource | null = null,
  severity: CautionSeverity | null = null,
  limit = 200,
  date: "today" | "all" | string = "today",
): Promise<CautionsResponse> {
  const qs = new URLSearchParams({ state, limit: String(limit), date });
  if (source != null) qs.set("source", source);
  if (severity != null) qs.set("severity", severity);
  const res = await fetch(`/api/monitor/cautions?${qs.toString()}`, {
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`cautions fetch failed (HTTP ${res.status})`);
  }
  return (await res.json()) as CautionsResponse;
}

/** Resolve ONE open caution row (POST /cautions/resolve). 404s (an
 *  unknown id / an already-resolved row) throw — the caller refreshes. */
export async function resolveCaution(id: number): Promise<void> {
  const res = await fetch("/api/monitor/cautions/resolve", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ id }),
  });
  if (!res.ok) {
    throw new Error(`caution resolve failed (HTTP ${res.status})`);
  }
}

/** One caution to register (POST /cautions) — severity required,
 *  source defaults to service, dedupeKey defaults to the title.
 *  logContext (file / keyword / timeFrom / timeTo) rides into
 *  detail.log_context — how to locate the error in the logs; missing
 *  time bounds are stamped with the record time. */
export interface RegisterCautionInput {
  service: string;
  title: string;
  severity: CautionSeverity;
  source?: CautionSource;
  dedupeKey?: string;
  detail?: Record<string, unknown>;
  logContext?: {
    file?: string;
    keyword?: string;
    timeFrom?: string;
    timeTo?: string;
  };
}

/** Register ONE caution row (POST /api/monitor/cautions) — the write
 *  half of the trail (deduped on (service, dedupeKey) over open rows;
 *  a recurrence bumps occurrenceCount server-side). */
export async function registerCaution(input: RegisterCautionInput): Promise<void> {
  const res = await fetch("/api/monitor/cautions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(input),
  });
  if (!res.ok) {
    throw new Error(`caution register failed (HTTP ${res.status})`);
  }
}
