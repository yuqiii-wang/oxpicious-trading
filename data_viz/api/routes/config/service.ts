/**
 * GET/PUT/DELETE /api/config/service — the Service config tab (the
 * service_config/ static tree).
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import { HttpError } from "../../lib/http.js";
import {
  deleteServiceConfigEntry,
  deriveServicePriority,
  readDefaultServiceConfig,
  readServiceConfig,
  validParallelServiceEntries,
  writeServiceConfigEntry,
  type ServiceConfigEntry,
} from "../../services/infra/static-config.service.js";
import { readOrchestrationTiers } from "../../services/infra/orchestration.service.js";

const router = Router();

// ---------------------------------------------------------------------------
//  Service config — service_config/ tree
// ---------------------------------------------------------------------------

/** Closed freq vocabulary for NON-RESIDENT tasks (the one-time start
 *  cadence; the retired "always" labeling moved to is_resident
 *  2026-11-20), shared by validation here and the editor's dropdown in
 *  the UI. */
const FREQ_VALUES = [
  "daily",
  "weekly",
  "monthly",
  "quarterly",
  "semiannually",
  "once",
  "occasionally",
  "on_demand",
] as const;

export interface ServiceConfigPayload {
  service: string;
  maxParallel: number;
  maxParallelRuns: number | null;
  includedParallelServices: string[];
  excludedParallelServices: string[];
  /** true = an always-live resident daemon (freq null); false = a
   *  one-time task whose freq orchestrates when it starts. */
  isResident: boolean;
  /** The one-time task's start cadence — null for a resident. */
  freq: string | null;
  /** The service's own daily start time "HH:MM" Asia/Shanghai (what
   *  time to run given a due date — the arrangement's daily boundary;
   *  null = the code fallback 15:30). Null on a resident. */
  startTime: string | null;
  /** The tasks whose data must be loaded before this one starts — the
   *  nightly task engine's dependency graph (service_config
   *  dependent_prev_task, 2026-12-13): service names, rooted dotted
   *  prefixes, or bare orchestration tier names (downloads_daily =
   *  every task of that tier file); empty = starts on its own verdict. */
  dependentPrevTask: string[];
  /** The orchestration give-way rank (higher = wins conflicts). */
  priority: number;
  schedule: string | null;
  notes: string | null;
  sourceRef: string;
  updatedAt: string;
}

function toServicePayload(e: ServiceConfigEntry): ServiceConfigPayload {
  return {
    service: e.service,
    maxParallel: e.max_parallel,
    maxParallelRuns: e.max_parallel_runs,
    includedParallelServices: e.included_parallel_services,
    excludedParallelServices: e.excluded_parallel_services,
    isResident: e.is_resident,
    freq: e.freq,
    startTime: e.start_time,
    dependentPrevTask: e.dependent_prev_task,
    priority: e.priority,
    schedule: e.schedule,
    notes: e.notes,
    sourceRef: e.source_ref,
    updatedAt: e.updated_at,
  };
}

/** GET /api/config/service — the whole service-config inventory plus the
 *  default.json fallback entry. */
router.get("/service", (_req: Request, res: Response) => {
  res.json({
    success: true,
    generatedAt: new Date().toISOString(),
    rows: readServiceConfig().map(toServicePayload),
    default: toServicePayload(readDefaultServiceConfig()),
  });
});

/** Validate + normalize a service-config entry from the wire (throws
 *  HttpError 400 INVALID_PARAM with a user-presentable message). */
function parseServiceEntry(body: unknown): ServiceConfigEntry {
  const b = (typeof body === "object" && body != null ? body : {}) as Record<string, unknown>;
  const service = typeof b.service === "string" ? b.service.trim() : "";
  if (
    service !== "default" &&
    !/^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*$/.test(service)
  ) {
    throw new HttpError(400, "INVALID_PARAM","service must be a dotted name like builds.etf (or 'default')");
  }
  const maxParallel = Number(b.maxParallel);
  if (!Number.isInteger(maxParallel) || maxParallel < 1) {
    throw new HttpError(400, "INVALID_PARAM","maxParallel must be an integer >= 1");
  }
  // The in-service RUN cap (the deep-agents summary generation today):
  // null = unset (the code default of one at a time) or an integer >= 1.
  // Independent of maxParallel — that one caps the SERVICE PROCESSES,
  // this one caps the parallel RUNS inside the one daemon.
  let maxParallelRuns: number | null = null;
  if (b.maxParallelRuns != null) {
    maxParallelRuns = Number(b.maxParallelRuns);
    if (!Number.isInteger(maxParallelRuns) || maxParallelRuns < 1) {
      throw new HttpError(400, "INVALID_PARAM","maxParallelRuns must be an integer >= 1 or null");
    }
  }
  // The resident flag: true = always-live daemon (no freq); false =
  // one-time task (freq required). Must be an explicit boolean.
  const isResident = b.isResident;
  if (typeof isResident !== "boolean") {
    throw new HttpError(400, "INVALID_PARAM","isResident must be true or false");
  }
  let freq: string | null = null;
  if (isResident) {
    if (b.freq != null) {
      throw new HttpError(400, "INVALID_PARAM","freq must be null for a resident (isResident true — an always-live service has no cadence)");
    }
  } else {
    freq = typeof b.freq === "string" ? b.freq : "";
    if (!(FREQ_VALUES as readonly string[]).includes(freq)) {
      throw new HttpError(400, "INVALID_PARAM",`freq must be one of: ${FREQ_VALUES.join(" | ")} (or null when isResident)`);
    }
  }
  // The daily start time "HH:MM" Asia/Shanghai — what time to run given
  // a due date (the arrangement's daily due boundary; null = the code
  // fallback 15:30, _common/service_heartbeat.py DEFAULT_START_TIME).
  // Like freq, a resident carries none (no cadence at all).
  let startTime: string | null = null;
  if (b.startTime != null) {
    if (
      typeof b.startTime !== "string" ||
      !/^([01]\d|2[0-3]):([0-5]\d)$/.test(b.startTime)
    ) {
      throw new HttpError(400, "INVALID_PARAM","startTime must be 'HH:MM' Asia/Shanghai (00:00–23:59) or null");
    }
    startTime = b.startTime;
  }
  if (isResident && startTime != null) {
    throw new HttpError(400, "INVALID_PARAM","startTime must be null for a resident (no cadence — same rule as freq)");
  }
  // The orchestration give-way rank: an optional integer >= 0 — absent
  // (or invalid) derives from isResident/freq + service domain (same
  // fallback as the tree read path; keep an explicit value in sync with
  // the cadence).
  let priority: number;
  if (b.priority == null) {
    priority = deriveServicePriority(service, freq, isResident);
  } else {
    priority = Number(b.priority);
    if (!Number.isInteger(priority) || priority < 0) {
      throw new HttpError(400, "INVALID_PARAM","priority must be an integer >= 0 (or null to derive from freq)");
    }
  }
  // Parallel-services lists: arrays of rooted dotted prefixes that must
  // NAME a real scope / sub-scope path / service — the valid-entry set is
  // derived from the existing service_config/ inventory (every dotted
  // prefix of every service name), so a typo'd entry is a 400 instead of
  // a list the runtime guards silently never match.
  const validEntries = validParallelServiceEntries();
  // The orchestration TIER names (scripts/orchestration/<tier>.json
  // stems) are a second valid vocabulary for dependent_prev_task alone:
  // "downloads_daily" = every task of that tier file.
  const tierNames = new Set(readOrchestrationTiers().map((t) => t.tier));
  const parseParallelList = (
    v: unknown,
    field: string,
    alsoAllowed: Set<string> = new Set(),
  ): string[] => {
    if (v == null) return [];
    if (!Array.isArray(v) || v.some((e) => typeof e !== "string")) {
      throw new HttpError(400, "INVALID_PARAM",`${field} must be an array of dotted names`);
    }
    const out: string[] = [];
    for (const e of v as string[]) {
      const entry = e.trim();
      if (entry === "") continue;
      if (!/^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*$/.test(entry)) {
        throw new HttpError(400, "INVALID_PARAM",
          `${field} entries must be dotted names (scope, sub-scope path, or full service name), got '${entry}'`,
        );
      }
      if (!validEntries.has(entry) && !alsoAllowed.has(entry)) {
        throw new HttpError(400, "INVALID_PARAM",
          `${field} entry '${entry}' matches no scope, sub-scope path, or service in the service_config tree` +
            (alsoAllowed.size > 0 ? " and names no orchestration tier" : ""),
        );
      }
      if (!out.includes(entry)) out.push(entry);
    }
    return out;
  };
  const included = parseParallelList(
    b.includedParallelServices,
    "includedParallelServices",
  );
  const excluded = parseParallelList(
    b.excludedParallelServices,
    "excludedParallelServices",
  );
  // A service runs in parallel iff it is included AND not excluded — one
  // entry cannot be in both lists (the UI dropdowns already enforce this;
  // this is the non-UI backstop).
  const both = included.filter((e) => excluded.includes(e));
  if (both.length > 0) {
    throw new HttpError(400, "INVALID_PARAM",
      `entries cannot be in both parallel lists: ${both.join(", ")}`,
    );
  }
  // dependent_prev_task — the nightly task engine's dependency list
  // (the task starts once the data of every entry is loaded). Same
  // dotted-name vocabulary as the parallel lists, plus the bare
  // orchestration tier names; a typo'd entry is a 400 here instead of
  // an entry the Python graph drops with a caution, and a task never
  // names itself (the graph would only lose the back-edge).
  const dependentPrevTask = parseParallelList(
    b.dependentPrevTask,
    "dependentPrevTask",
    tierNames,
  );
  if (dependentPrevTask.includes(service)) {
    throw new HttpError(400, "INVALID_PARAM",
      `dependentPrevTask: a task cannot depend on itself (${service})`,
    );
  }
  const strOrNull = (v: unknown, field: string): string | null => {
    if (v == null) return null;
    if (typeof v !== "string") throw new HttpError(400, "INVALID_PARAM",`${field} must be a string or null`);
    return v;
  };
  const sourceRef = strOrNull(b.sourceRef, "sourceRef");
  if (sourceRef == null || sourceRef === "") {
    throw new HttpError(400, "INVALID_PARAM","sourceRef is required (relative file paths, ';'-separated)");
  }
  return {
    service,
    max_parallel: maxParallel,
    max_parallel_runs: maxParallelRuns,
    included_parallel_services: included,
    excluded_parallel_services: excluded,
    is_resident: isResident,
    freq,
    start_time: startTime,
    dependent_prev_task: dependentPrevTask,
    priority,
    schedule: strOrNull(b.schedule, "schedule"),
    notes: strOrNull(b.notes, "notes"),
    source_ref: sourceRef,
    updated_at: "", // stamped by the writer
  };
}

/** PUT /api/config/service — create/update ONE service's entry (the
 *  service name picks the tree file; "default" edits the fallback).
 *  updated_at is stamped server-side. */
router.put("/service", (req: Request, res: Response) => {
  const saved = writeServiceConfigEntry(parseServiceEntry(req.body));
  res.json({ success: true, entry: toServicePayload(saved) });
});

/** DELETE /api/config/service/:service — remove a service's tree file so
 *  the default.json fallback applies to it again. */
router.delete("/service/:service", (req: Request, res: Response) => {
  const service = req.params.service ?? "";
  const existed = deleteServiceConfigEntry(service);
  if (!existed) {
    throw HttpError.notFound(
      `no service_config file for ${service} (fallback already applies)`,
    );
  }
  res.json({ success: true });
});

export default router;
