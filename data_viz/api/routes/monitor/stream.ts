/**
 * GET /stream — the resident (always-on) processes' heartbeat/watchdog
 * status + the batch pipeline process rows (last-run state + never-run
 * registrations), each with its RESOURCE footprint (2026-11-27: the
 * self-sampled CPU / RAM / VRAM + the life's peaks), plus the host-level
 * snapshot (`host`). Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import { wrapAsync } from "../../lib/http.js";
import { query } from "../../services/infra/db.service.js";
import { renderSqlView } from "@api/lib/sql-views";
import {
  maxParallelFor,
  readServiceConfig,
  serviceConfigLooseFor,
} from "../../services/infra/static-config.service.js";
import {
  FREQ_PERIOD_MS,
  HOST_REPORTER_SERVICE,
  SERVICE_CATALOG,
  STALE_AFTER_S,
  WATCHDOG_SERVICE,
  type HostResource,
  parseHostSample,
  reapDeadLedgerRuns,
} from "./_shared.js";

const router = Router();

interface BeatRow {
  service: string;
  pid: number;
  started_at: Date;
  beat_at: Date;
  beat_age_s: number;
  scope: string;
  sub_scope: string | null;
  stop_reason: string | null;
  is_normal_exit: boolean | null;
  stopped_at: Date | null;
  live_parallel: number;
  /** The child-REPORTED progress (2026-11-21 control unification Phase
   *  4 — smallint codes + the index-decoded labels; null = never
   *  reported). The phase machine: downloading | reading | writing; the
   *  run state: running | pausing | paused | done. */
  progress_phase: number | null;
  progress_state: number | null;
  progress_at: Date | null;
  progress_age_s: number | null;
  progress_phase_label: string | null;
  progress_state_label: string | null;
  /** The chunk-progress repair header (2026-12-05): the service's
   *  chunked-run state from monitor.non_daily_task_state (decoded
   *  through the non_daily_run_state label domain) + its
   *  monitor.non_daily_progress ledger aggregate. null/0 = never ran
   *  through the chunk engine. The aggregate's two levels (2026-12-06):
   *  chunks_* the top-level chunks (parent_key IS NULL), units_* the
   *  data units under them (one report period each for the report
   *  crawls), ledger_finished "is it all finished?" (every row done;
   *  null = never chunked), remaining_* the capped not-done samples. */
  chunk_run_state: number | null;
  chunk_run_state_label: string | null;
  chunk_kind: string | null;
  chunk_started_at: Date | null;
  chunk_updated_at: Date | null;
  chunks_total: number | null;
  chunks_done: number | null;
  chunks_failed: number | null;
  units_total: number | null;
  units_done: number | null;
  units_failed: number | null;
  ledger_finished: boolean | null;
  remaining_chunks: string[] | null;
  remaining_units: string[] | null;
  /** The resource footprint (2026-11-27 resource monitor): the row's
   *  LAST self-sample (written by the beat — _common/service_metrics.py)
   *  and the life's peaks (the view's LATERAL max() over
   *  monitor.service_resource_audit). null = not sampled. */
  cpu_pct: number | null;
  rss_bytes: number | null;
  vram_bytes: number | null;
  peak_cpu_pct: number | null;
  peak_rss_bytes: number | null;
  peak_vram_bytes: number | null;
}

/** One row's `host_sample` carrier (the host reporter's heartbeat row —
 *  host_resource.sql). */
interface HostSampleRow {
  service: string;
  beat_at: Date;
  stop_reason: string | null;
  host_sample: unknown;
}

/** One service's self-sampled resource footprint. Per-process GPU
 *  memory is only knowable from INSIDE a process under WSL, so every
 *  number is the process's own report. */
export interface ServiceResource {
  /** Process CPU over the last beat window (~60s) as a percent of the
   *  WHOLE machine (0-100 = every logical core busy); the process itself
   *  only — children are their own registered services. */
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

/** A watchdog restart, read from the merged trail: the dead life's row in
 *  monitor.service_audit, closed with a 'watchdog restart: …' exit_reason
 *  when the watchdog spawned the fresh process. */
interface RestartRow {
  service: string;
  ended_at: Date;
  pid: number;
  exit_reason: string;
  scope: string | null;
  sub_scope: string | null;
}

/** One resident process row (SERVICE_CATALOG — the always-on services:
 *  the area servers' residents + the watchdog's one scan charge).
 *  Liveness + the restart trail. The category was called "stream
 *  services" back when the resident set was only the market-data
 *  pollers. */
export interface ResidentProcessStatus {
  service: string;
  scope: string;
  subScope: string | null;
  pid: number | null;
  startedAt: string | null;
  beatAt: string | null;
  beatAgeS: number | null;
  status: "live" | "stale" | "stopped" | "down";
  stopReason: string | null;
  isNormalExit: boolean | null;
  stoppedAt: string | null;
  restarts24h: number;
  /** monitor.service_heartbeat.live_parallel / the max_parallel cap from
   *  the static JSON config (a registration auto-exits past the cap). */
  liveParallel: number | null;
  maxParallel: number | null;
  /** The child-REPORTED progress at its last safe checkpoint (Phase 4;
   *  index-decoded labels — null = never reported). The DERIVED progress
   *  (per-asset completeness) rides the fleet fold (/api/monitor/fleet),
   *  not this DB read. */
  progressPhase: string | null;
  progressState: string | null;
  progressAt: string | null;
  progressAgeS: number | null;
  /** The resource footprint (2026-11-27): null = never sampled (the
   *  row's last beat predates the resource monitor / a never-run row). */
  res: ServiceResource | null;
}

/** Non-resident pipeline process (batch builds / downloads / analyses /
 * llm / live runs): the heartbeat table's LAST-RUN state. "stale" means
 * the beat went quiet with no stop record — died without a record until
 * the watchdog's orphan pass marks it stopped. "never" marks a registered
 * service (service_config/ static tree) with NO heartbeat row at all —
 * it has never run. freq / schedule come from the service_config/ static
 * tree (how often the service is SUPPOSED to run — scripts/*.sh cadence;
 * on_demand for services without their own file). */
export interface ProcessStatus {
  service: string;
  scope: string;
  subScope: string | null;
  /** null only on "never" rows (no process ever). */
  pid: number | null;
  startedAt: string | null;
  beatAt: string | null;
  beatAgeS: number | null;
  status: "running" | "stale" | "stopped" | "never";
  stopReason: string | null;
  isNormalExit: boolean | null;
  stoppedAt: string | null;
  liveParallel: number | null;
  maxParallel: number | null;
  /** The task's start cadence from the service_config/ static tree —
   *  null for a resident (always lives; residents do not appear in this
   *  table, the value is defensive). */
  freq: string | null;
  /** The freq's auto-skip window in ms (FREQ_PERIOD_MS) — null when the
   *  freq has no checkable period (resident / occasionally / on_demand /
   *  once). The UI ambers a Last beat older than this against the
   *  supposed cadence. */
  freqPeriodMs: number | null;
  /** The service_config's own daily start time "HH:MM" Asia/Shanghai —
   *  what time of day a due run starts (null = the code fallback 15:30,
   *  _common/service_heartbeat.py DEFAULT_START_TIME; only the daily
   *  freq consumes it). */
  startTime: string | null;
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
   *  in one phase with no fresh report is the pre-hung-kill caution
   *  signal the plan's gap 5 names. */
  progressPhase: string | null;
  progressState: string | null;
  progressAt: string | null;
  progressAgeS: number | null;
  /** The chunk-progress repair (2026-12-05): the service's chunked-run
   *  state (idle | running | interrupted | done | failed — null = never
   *  ran through the chunk engine), what a chunk key is, and the
   *  ledger's counts — the progress bar's data. */
  chunkRunState: string | null;
  chunkKind: string | null;
  chunkStartedAt: string | null;
  chunkUpdatedAt: string | null;
  chunksTotal: number;
  chunksDone: number;
  chunksFailed: number;
  /** The ledger's data-unit level (2026-12-06): one report period per
   *  code for the report crawls — the fine grain of "what is done, what
   *  remains". `ledgerFinished` answers "is it all finished?" off the
   *  whole ledger (every chunk and every unit done; null = never ran
   *  through the chunk engine); remaining* are the capped not-done
   *  samples, failed first. */
  unitsTotal: number;
  unitsDone: number;
  unitsFailed: number;
  ledgerFinished: boolean | null;
  remainingChunks: string[];
  remainingUnits: string[];
  /** The LAST run's resource footprint (2026-11-27): cpuPct / rssBytes /
   *  vramBytes are its last sample, peak* its peaks; null = never
   *  sampled. */
  res: ServiceResource | null;
}

export interface MonitorStreamResponse {
  success: true;
  generatedAt: string;
  staleAfterS: number;
  watchdog: ResidentProcessStatus | null;
  /** The resident processes (SERVICE_CATALOG): always-on pollers,
   *  cluster servers, infra daemons — the whole always-on fleet (the
   *  completed 2026-11 resident migration), minus the watchdog itself
   *  (it gets its own row below). */
  services: ResidentProcessStatus[];
  processes: ProcessStatus[];
  /** The host-level snapshot (WSL VM memory, machine-wide CPU,
   *  device-wide GPU) from the host reporter's heartbeat row — null
   *  while the reporter has not beaten since the resource monitor landed
   *  or its beat is stale (a dead reporter's old numbers would lie). */
  host: HostResource | null;
  recentRestarts: Array<{
    service: string;
    scope: string | null;
    subScope: string | null;
    /** When the watchdog restarted the service = the dead life's ended_at. */
    restartedAt: string;
    /** The pid the restart replaced (the dead life's pid). */
    pid: number;
    reason: string;
  }>;
}

/** One beat row's resource footprint + peaks (the view's columns), with
 *  `gpuActive` from the host reporter's pid list — null when nothing
 *  was ever sampled (the row's last beat predates the resource
 *  monitor). */
function toResource(
  r: BeatRow,
  gpuPids: ReadonlySet<number>,
): ServiceResource | null {
  const sampled =
    r.cpu_pct != null ||
    r.rss_bytes != null ||
    r.vram_bytes != null ||
    r.peak_cpu_pct != null ||
    r.peak_rss_bytes != null ||
    r.peak_vram_bytes != null;
  if (!sampled) {
    return null;
  }
  return {
    cpuPct: r.cpu_pct,
    rssBytes: r.rss_bytes,
    vramBytes: r.vram_bytes,
    peakCpuPct: r.peak_cpu_pct,
    peakRssBytes: r.peak_rss_bytes,
    peakVramBytes: r.peak_vram_bytes,
    gpuActive: gpuPids.has(r.pid),
  };
}

function toStatus(
  expected: { service: string; scope: string; subScope: string | null },
  beat: BeatRow | undefined,
  restarts24h: Map<string, number>,
  gpuPids: ReadonlySet<number>,
): ResidentProcessStatus {
  if (!beat) {
    return {
      service: expected.service,
      scope: expected.scope,
      subScope: expected.subScope,
      pid: null,
      startedAt: null,
      beatAt: null,
      beatAgeS: null,
      status: "down",
      stopReason: null,
      isNormalExit: null,
      stoppedAt: null,
      restarts24h: restarts24h.get(expected.service) ?? 0,
      liveParallel: 0,
      maxParallel: maxParallelFor(expected.service), // static JSON config
      progressPhase: null,
      progressState: null,
      progressAt: null,
      progressAgeS: null,
      res: null,
    };
  }
  const status: ResidentProcessStatus["status"] =
    beat.stop_reason != null
      ? "stopped"
      : beat.beat_age_s <= STALE_AFTER_S
        ? "live"
        : "stale";
  return {
    service: expected.service,
    scope: beat.scope || expected.scope,
    subScope: beat.sub_scope ?? expected.subScope,
    pid: beat.pid,
    startedAt: beat.started_at.toISOString(),
    beatAt: beat.beat_at.toISOString(),
    beatAgeS: beat.beat_age_s,
    status,
    stopReason: beat.stop_reason,
    isNormalExit: beat.is_normal_exit,
    stoppedAt: beat.stopped_at ? beat.stopped_at.toISOString() : null,
    restarts24h: restarts24h.get(expected.service) ?? 0,
    liveParallel: beat.live_parallel,
    maxParallel: maxParallelFor(expected.service), // static JSON config
    progressPhase: beat.progress_phase_label,
    progressState: beat.progress_state_label,
    progressAt: beat.progress_at ? beat.progress_at.toISOString() : null,
    progressAgeS: beat.progress_age_s,
    res: toResource(beat, gpuPids),
  };
}

/** The finite window of ``freq`` (null = no checkable period: the
 *  no-window freqs, a resident's null freq, "once" whose any-success
 *  rule never lapses, and unknown values). JSON-serializable form of
 *  FREQ_PERIOD_MS — the pipeline-process rows carry it so the UI can
 *  amber an overdue Last beat against the supposed cadence. */
function freqPeriodMsFor(freq: string | null): number | null {
  const period = freq == null ? null : FREQ_PERIOD_MS[freq] ?? null;
  return period != null && Number.isFinite(period) ? period : null;
}

/** GET /api/monitor/stream */
router.get("/stream", wrapAsync(async (_req: Request, res: Response) => {
  // The dead-run reap (2026-12-06) before the chunk-ledger columns are
  // read: a killed child's run must not keep reading `running` on its
  // (already stopped) row. Throttled + best effort (see _shared.ts).
  await reapDeadLedgerRuns();
  // The liveness reads ride the LAG-GATED routed read (db.service query()):
  // during a replica WAL-replay burst (a --force rebuild streaming GBs of
  // WAL) the raw replica pool would serve minutes-old heartbeats and the
  // page would show every healthy service stale/down — the probe routes
  // the reads to the primary while the backlog exceeds 64 MB.
  const beatsView = renderSqlView("data_viz/api/routes/monitor/stream_heartbeats");
  const restartsView = renderSqlView(
    "data_viz/api/routes/monitor/stream_watchdog_restarts",
  );
  const counts24hView = renderSqlView(
    "data_viz/api/routes/monitor/stream_restarts_24h",
  );
  const beats = await query<BeatRow>(beatsView.sql, beatsView.params);
  // The watchdog restart trail, merged into service_audit: the dead
  // life's row closed with a 'watchdog restart: …' exit_reason.
  const restarts = await query<RestartRow>(
    restartsView.sql,
    restartsView.params,
  );
  const counts = await query<{ service: string; restarts_24h: string }>(
    counts24hView.sql,
    counts24hView.params,
  );
  const restarts24h = new Map(
    counts.rows.map((r) => [r.service, Number(r.restarts_24h)]),
  );
  const byService = new Map(beats.rows.map((r) => [r.service, r]));
  // The host-level snapshot rides the host reporter's own heartbeat row
  // (one extra read; the LATERAL peaks ride the beats view). A reporter
  // beat older than the stale threshold — or a STOPPED reporter (its
  // beat_at is fresh but the snapshot no longer is) — drops the
  // snapshot: its GPU / RAM numbers describe a moment that has passed.
  const hostView = renderSqlView("data_viz/api/routes/monitor/host_resource", {
    host_reporter: HOST_REPORTER_SERVICE,
  });
  const hostRows = await query<HostSampleRow>(hostView.sql, hostView.params);
  const reporter = hostRows.rows[0];
  const reporterAgeMs = reporter ? Date.now() - reporter.beat_at.getTime() : Infinity;
  const parsedHost =
    reporter && reporter.stop_reason == null && reporterAgeMs <= STALE_AFTER_S * 1000
      ? parseHostSample(reporter.host_sample, reporter.beat_at)
      : null;
  const host: HostResource | null = parsedHost ? parsedHost.host : null;
  const gpuPids: ReadonlySet<number> = parsedHost ? parsedHost.gpuPids : new Set();

  const statuses = SERVICE_CATALOG.map((c) =>
    toStatus(c, byService.get(c.service), restarts24h, gpuPids),
  );

  // Batch pipelines: heartbeat rows outside the resident catalog —
  // their LAST-RUN state (run history is /stream/runs on demand).
  const catalog = new Set(SERVICE_CATALOG.map((c) => c.service));
  const processes: ProcessStatus[] = beats.rows
    .filter((r) => !catalog.has(r.service))
    .map((r): ProcessStatus => {
      const status: ProcessStatus["status"] =
        r.stop_reason != null
          ? "stopped"
          : r.beat_age_s <= STALE_AFTER_S
            ? "running"
            : "stale";
      // Supposed-run cadence from the service_config/ static tree (the
      // default.json fallback supplies on_demand for unlisted services).
      // Loose lookup: the service name comes from the heartbeat table —
      // a row with an unusable name must degrade to defaults, not 500.
      const cfg = serviceConfigLooseFor(r.service);
      return {
        service: r.service,
        scope: r.scope || "unknown",
        subScope: r.sub_scope,
        pid: r.pid,
        startedAt: r.started_at.toISOString(),
        beatAt: r.beat_at.toISOString(),
        beatAgeS: r.beat_age_s,
        status,
        stopReason: r.stop_reason,
        isNormalExit: r.is_normal_exit,
        stoppedAt: r.stopped_at ? r.stopped_at.toISOString() : null,
        liveParallel: r.live_parallel,
        maxParallel: cfg.max_parallel, // static JSON config
        freq: cfg.freq,
        freqPeriodMs: freqPeriodMsFor(cfg.freq),
        startTime: cfg.start_time,
        schedule: cfg.schedule,
        notes: cfg.notes,
        sourceRef: cfg.source_ref,
        dependentPrevTask: cfg.dependent_prev_task,
        progressPhase: r.progress_phase_label,
        progressState: r.progress_state_label,
        progressAt: r.progress_at ? r.progress_at.toISOString() : null,
        progressAgeS: r.progress_age_s,
        chunkRunState: r.chunk_run_state_label,
        chunkKind: r.chunk_kind,
        chunkStartedAt: r.chunk_started_at
          ? r.chunk_started_at.toISOString()
          : null,
        chunkUpdatedAt: r.chunk_updated_at
          ? r.chunk_updated_at.toISOString()
          : null,
        chunksTotal: r.chunks_total ?? 0,
        chunksDone: r.chunks_done ?? 0,
        chunksFailed: r.chunks_failed ?? 0,
        unitsTotal: r.units_total ?? 0,
        unitsDone: r.units_done ?? 0,
        unitsFailed: r.units_failed ?? 0,
        ledgerFinished: r.ledger_finished ?? null,
        remainingChunks: r.remaining_chunks ?? [],
        remainingUnits: r.remaining_units ?? [],
        res: toResource(r, gpuPids),
      };
    });
  // Registered services that NEVER ran: config-tree entries without any
  // heartbeat row (and outside the resident catalog) — "never" rows so
  // the full-history catalog covers the whole registration, not just
  // what has beaten.
  const beatServices = new Set(beats.rows.map((r) => r.service));
  for (const c of readServiceConfig()) {
    if (c.service === "default" || catalog.has(c.service) || beatServices.has(c.service)) {
      continue;
    }
    processes.push({
      service: c.service,
      // No registration → no recorded scope; the dotted name's head is
      // the natural grouping the scope filter already uses.
      scope: c.service.split(".")[0] ?? "unknown",
      subScope: null,
      pid: null,
      startedAt: null,
      beatAt: null,
      beatAgeS: null,
      status: "never",
      stopReason: null,
      isNormalExit: null,
      stoppedAt: null,
      liveParallel: 0,
      maxParallel: c.max_parallel,
      freq: c.freq,
      freqPeriodMs: freqPeriodMsFor(c.freq),
      startTime: c.start_time,
      schedule: c.schedule,
      notes: c.notes,
      sourceRef: c.source_ref,
      dependentPrevTask: c.dependent_prev_task,
      progressPhase: null,
      progressState: null,
      progressAt: null,
      progressAgeS: null,
      chunkRunState: null,
      chunkKind: null,
      chunkStartedAt: null,
      chunkUpdatedAt: null,
      chunksTotal: 0,
      chunksDone: 0,
      chunksFailed: 0,
      unitsTotal: 0,
      unitsDone: 0,
      unitsFailed: 0,
      ledgerFinished: null,
      remainingChunks: [],
      remainingUnits: [],
      res: null,
    });
  }
  processes.sort((a, b) => {
    if (a.status !== b.status) {
      const rank = (s: ProcessStatus["status"]) =>
        s === "running" ? 0 : s === "never" ? 2 : 1;
      return rank(a.status) - rank(b.status);
    }
    return a.service.localeCompare(b.service);
  });

  const body: MonitorStreamResponse = {
    success: true,
    generatedAt: new Date().toISOString(),
    staleAfterS: STALE_AFTER_S,
    watchdog:
      statuses.find((s) => s.service === WATCHDOG_SERVICE) ?? null,
    services: statuses.filter((s) => s.service !== WATCHDOG_SERVICE),
    processes,
    host,
    recentRestarts: restarts.rows.map((r) => ({
      service: r.service,
      scope: r.scope,
      subScope: r.sub_scope,
      restartedAt: r.ended_at.toISOString(),
      pid: r.pid,
      reason: r.exit_reason,
    })),
  };
  res.json(body);
}));

export default router;
