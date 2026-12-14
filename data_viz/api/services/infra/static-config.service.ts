/**
 * Static JSON config service — shared read/write access to the repo's
 * static config files under database/sql/monitoring/static/.
 *
 * These files replaced the monitor.service_config and
 * monitor.external_request_config DB tables (10_static_json_config.sql
 * dropped them 2026-10-10): the CONFIG of record lives in git, so config
 * changes are code-reviewed edits instead of out-of-band UPDATEs. The
 * Python side reads the same files — _common/service_heartbeat.py's
 * max_parallel_for() is the runtime claim guard's cap source and must
 * stay shape-compatible with the service_config/ tree.
 *
 * Files (snake_case keys mirroring the retired tables' columns):
 *
 *   service_config/ — a DIRECTORY TREE, one file per service.
 *     The service's dotted name IS the path:
 *     downloads/stream/szse/price.json ← "downloads.stream.szse.price".
 *     Each file holds that service's ONE config object:
 *     { service, max_parallel, max_parallel_runs,
 *     included_parallel_services,
 *     excluded_parallel_services, is_resident, freq, start_time,
 *     schedule, notes,
 *     source_ref (the
 *     config's code location(s) as RELATIVE FILE PATHS only —
 *     never line numbers; ';'-separated when several), updated_at }.
 *     max_parallel is the concurrency CAP (read at registration by
 *     _common/service_heartbeat.py — keep the shape compatible).
 *     is_resident splits the fleet in two: true = an ALWAYS-LIVE
 *     resident daemon (the resident supervisor / ensure-up path keeps
 *     it up; freq null — cadence does not apply); false = a one-time
 *     task whose freq (daily | weekly | monthly | quarterly |
 *     semiannually | once | occasionally | on_demand — the retired
 *     "always" labeling moved to is_resident 2026-11-20) orchestrates
 *     when it starts, shown on the Service Monitor page's Pipeline
 *     processes table. The two
 *     parallel-services lists gate CROSS-service parallelism (empty
 *     included = unrestricted; non-empty = whitelist; excluded = denylist;
 *     entries are rooted dotted prefixes — a scope, a sub-scope path, or
 *     the full service name; more specific wins on conflict, name >
 *     sub-scope > scope, ties to excluded) — enforced at registration by
 *     _common/service_heartbeat.py and previewed by the UI run guard.
 *     max_parallel_runs is the OPTIONAL in-service RUN cap for a
 *     concurrent-safe always-on daemon (null = the code default): how
 *     many of the service's own work items may run in parallel inside
 *     the ONE process — today only the deep-agents server's
 *     analysis-summary generation reads it (ai-summary.service.ts);
 *     _common/service_heartbeat.py ignores it.
 *
 *     default.json (tree ROOT, not part of the inventory) is the
 *     FALLBACK for services without their own file: max_parallel cap 1
 *     + freq "on_demand" (lookups substitute the requesting service's
 *     name).
 *
 *   external_request_config/ — a DIRECTORY TREE, one file per service.
 *     The service's dotted name IS the path (same layout):
 *     downloads/stream/szse/price.json ← "downloads.stream.szse.price".
 *     Each file holds ONLY that service's rows (an array sorted by
 *     request_type; the service field stays on every row so reads can
 *     concat blindly): { service, request_type, resource_type (0 http |
 *     1 llm label code — decode at the boundary via
 *     decodeLabel("ext_resource")), sleep_sec, sleep_jitter,
 *     poll_interval_sec, max_retries, retry_backoff_sec,
 *     timeout_connect_sec, timeout_read_sec, rotate_browser_profile,
 *     add_random_param, enable_host_tracking, host_block_cooldown_sec,
 *     settle_sleep_sec, urls, notes, source_ref (the config's code
 *     location(s) as RELATIVE FILE PATHS only — never line numbers;
 *     ';'-separated when several), updated_at } — the
 *     per-(service, request_type) pacing / anti-bot inventory.
 *     settle_sleep_sec is the Playwright flows' post-navigation settle
 *     wait (null elsewhere); urls is the row's ENDPOINT INVENTORY
 *     ({role: url} — the URLs the service's requests hit, '{code}'-style
 *     templates allowed), read at runtime ONLY from the service's own
 *     file by _common/request_config.py service_urls() — the
 *     default.json fallback carries neither field.
 *
 *     default.json (tree ROOT, not part of the inventory) is the
 *     FALLBACK for services without their own file: extRequestConfigFor
 *     substitutes it (repo-wide 60s anti-bot cooldown) whenever a
 *     service file is missing.
 *
 *   deep_agent_config — a SINGLE file (deep_agent_config.json), the
 *     deep agent's RUN LIMITS: the LLM-request budget knobs (conversation
 *     step caps, recursion bound, plan-tree caps, subagent fan-out,
 *     per-request output ceiling, findings-bridge and eager-prompt
 *     budgets) the harness hardcoded before 2026-11-03. Read per run by
 *     llm_agents/deep_agents/limits.py (fail-soft, mtime-cached — edits
 *     take effect on the next run, no daemon restart); the AI page's
 *     Run Limits panel edits it through the Config route.
 *
 * Reads are cached per file mtime (the files are tiny; the cache only
 * exists so a burst of requests in one poll tick doesn't re-read the
 * disk). Writes stamp updated_at, keep the files' canonical shape
 * (sorted keys / rows, 2-space indent + trailing newline — the same
 * format the migration generator wrote) and land atomically: temp file
 * in the same dir, then rename, so a concurrent reader never sees a
 * torn file.
 */
import fs from "fs";
import path from "path";

// ---------------------------------------------------------------------------
//  Paths — database/sql/monitoring/static/ at the REPO ROOT (four levels
//  above this file's dir: infra → services → api → data_viz → repo root),
//  the same file the deep-agent daemon reads (limits.run_limits).
// ---------------------------------------------------------------------------
const STATIC_CONFIG_DIR = path.resolve(
  import.meta.dirname ?? __dirname,
  "..",
  "..",
  "..",
  "..",
  "database",
  "sql",
  "monitoring",
  "static",
);
const SERVICE_CONFIG_DIR = path.join(STATIC_CONFIG_DIR, "service_config");
/** The fallback file at the tree root — NOT part of the per-service
 *  inventory (excluded from the walk and protected on the write path). */
const SERVICE_CONFIG_DEFAULT_PATH = path.join(SERVICE_CONFIG_DIR, "default.json");
const EXT_REQUEST_CONFIG_DIR = path.join(
  STATIC_CONFIG_DIR,
  "external_request_config",
);
/** The fallback file at the tree root — NOT part of the per-service
 *  inventory (excluded from the walk and protected on the write path). */
const EXT_REQUEST_DEFAULT_PATH = path.join(
  EXT_REQUEST_CONFIG_DIR,
  "default.json",
);

/** The repo-wide default when a service has no override (mirror of
 *  _common/service_heartbeat.py DEFAULT_MAX_PARALLEL). */
export const DEFAULT_MAX_PARALLEL = 1;
/** The in-service RUN cap default when a service's file carries no
 *  max_parallel_runs (mirror of the bridge's own fallback — one run at a
 *  time, the pre-2026-11-01 behavior). */
export const DEFAULT_MAX_PARALLEL_RUNS = 1;
/** The fallback freq when a service has no file of its own (the
 *  default.json entry's value). */
export const DEFAULT_SERVICE_FREQ = "on_demand";

// ---------------------------------------------------------------------------
//  Shapes
// ---------------------------------------------------------------------------

/** One service_config/ tree entry — a service's concurrency cap + its
 *  supposed-run cadence mirrored from scripts/*.sh + its cross-service
 *  parallel-services lists (included = whitelist, empty = unrestricted;
 *  excluded = denylist; entries are rooted dotted prefixes — scope,
 *  sub-scope path, or full service name; more specific wins on conflict,
 *  ties to excluded; same contract as _common/service_heartbeat.py). */
export interface ServiceConfigEntry {
  service: string;
  max_parallel: number;
  /** Optional in-service RUN cap for a concurrent-safe daemon (how many
   *  of the service's own work items may run in parallel inside the ONE
   *  process — the deep-agents summary generation today); null = the
   *  code default (one at a time). The heartbeat process cap is
   *  max_parallel and stays independent. */
  max_parallel_runs: number | null;
  included_parallel_services: string[];
  excluded_parallel_services: string[];
  /** true = an ALWAYS-LIVE resident daemon (the resident supervisor /
   *  ensure-up path keeps it up); false = a one-time task whose freq
   *  orchestrates when it starts. */
  is_resident: boolean;
  /** daily | weekly | monthly | quarterly | semiannually | once |
   *  occasionally | on_demand — the one-time task's start cadence;
   *  null for a resident (is_resident true: cadence does not apply).
   *  default.json fallback: on_demand. */
  freq: string | null;
  /** The service's own daily start time "HH:MM" Asia/Shanghai — what
   *  time to run given a due date (the arrangement's daily due
   *  boundary: downloads 15:30, the nightly-chain stages 21:00; null =
   *  the code fallback 15:30, _common/service_heartbeat.py
   *  DEFAULT_START_TIME). Only the daily freq consumes it — the week /
   *  month / quarter calendar boundaries stay midnight; a resident
   *  carries null (no cadence at all). */
  start_time: string | null;
  /** The tasks whose DATA must be loaded before this one starts — the
   *  nightly task engine's dependency graph (2026-12-13; Python reader
   *  _common/service_heartbeat.py dependent_prev_task_for, the graph in
   *  server_cluster/maintainer/task_graph.py). Entries are service
   *  names, rooted dotted prefixes, or bare orchestration tier names
   *  (downloads_daily = every task of that tier file); empty = starts
   *  on its own verdict. */
  dependent_prev_task: string[];
  /** The orchestration give-way rank — higher wins conflicts (a build
   *  stops for a download; less frequent gives way to more frequent; a
   *  resident outranks daily). The file's explicit int when it carries
   *  one, else derived from is_resident/freq + service domain
   *  (deriveServicePriority — the TS mirror of
   *  _common/service_heartbeat.py derive_priority, which is the
   *  authoritative loader). */
  priority: number;
  /** Human-readable timing detail (null on the fallback). */
  schedule: string | null;
  notes: string | null;
  source_ref: string;
  updated_at: string;
}

/** One external-request config row (snake_case = the retired
 *  table's columns; resource_type is still the static.label_dim
 *  'ext_resource' SMALLINT code — 0 http | 1 llm). */
export interface ExtRequestConfigRow {
  service: string;
  request_type: string;
  resource_type: number;
  sleep_sec: number | null;
  sleep_jitter: number | null;
  poll_interval_sec: number | null;
  max_retries: number | null;
  retry_backoff_sec: number | null;
  timeout_connect_sec: number | null;
  timeout_read_sec: number | null;
  rotate_browser_profile: boolean;
  add_random_param: boolean;
  enable_host_tracking: boolean;
  host_block_cooldown_sec: number | null;
  /** Playwright flows' post-navigation settle wait (null = the flow keeps
   *  its own behavior). */
  settle_sleep_sec: number | null;
  /** The row's endpoint inventory {role: url} (null = none) — the same
   *  map _common/request_config.py service_urls() reads at runtime. */
  urls: Record<string, string> | null;
  notes: string | null;
  source_ref: string;
  updated_at: string;
}

// ---------------------------------------------------------------------------
//  mtime-cached read
// ---------------------------------------------------------------------------

interface CacheEntry<T> {
  mtimeMs: number;
  value: T;
}

const cache = new Map<string, CacheEntry<unknown>>();

/** mtime-cached JSON read — shared with orchestration.service (the
 *  scripts/orchestration/ step files use the same read discipline). */
export function readJsonCached<T>(file: string, fallback: T): T {
  let stat: fs.Stats;
  try {
    stat = fs.statSync(file);
  } catch {
    cache.delete(file);
    return fallback;
  }
  const hit = cache.get(file);
  if (hit && hit.mtimeMs === stat.mtimeMs) {
    return hit.value as T;
  }
  try {
    const value = JSON.parse(fs.readFileSync(file, "utf-8")) as T;
    cache.set(file, { mtimeMs: stat.mtimeMs, value });
    return value;
  } catch (err) {
    // Unparseable config must never take the API down — serve the
    // fallback; the write path or a git edit fixes the file.
    console.error(`[static-config] could not parse ${file}:`, err);
    cache.delete(file);
    return fallback;
  }
}

// ---------------------------------------------------------------------------
//  service_config/ — the per-service tree (cap + supposed-run freq)
// ---------------------------------------------------------------------------

const SERVICE_ENTRY_FALLBACK: ServiceConfigEntry = {
  service: "",
  max_parallel: DEFAULT_MAX_PARALLEL,
  max_parallel_runs: null,
  included_parallel_services: [],
  excluded_parallel_services: [],
  is_resident: false,
  freq: DEFAULT_SERVICE_FREQ,
  start_time: null,
  dependent_prev_task: [],
  priority: 0,
  schedule: null,
  notes: null,
  source_ref: "",
  updated_at: "",
};

/** A valid parallel-services entry: a rooted dotted prefix of a service
 *  name (scope / sub-scope path / full name — same segment charset). */
const DOTTED_PREFIX_RE = /^[A-Za-z0-9_-]+(\.[A-Za-z0-9_-]+)*$/;

/** JSON value → sanitized parallel-services list: string entries matching
 *  the dotted-prefix pattern are kept (deduped, first occurrence wins),
 *  anything else dropped — a malformed entry must never block a read. */
export function normalizeParallelServices(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  const out: string[] = [];
  for (const v of value) {
    if (typeof v === "string" && DOTTED_PREFIX_RE.test(v) && !out.includes(v)) {
      out.push(v);
    }
  }
  return out;
}

/** Every valid parallel-services entry, derived from the EXISTING
 *  service_config/ inventory: split each service name on "." and hash
 *  every dotted prefix — one segment = a scope ("downloads"), two or more
 *  = a sub-scope path ("downloads.stock"), the full name = a service.
 *  The write path (PUT /api/config/service) rejects entries outside this
 *  set, so a list can only ever name real scopes / services. */
export function validParallelServiceEntries(): Set<string> {
  const entries = new Set<string>();
  for (const { service } of readServiceConfig()) {
    const segments = service.split(".");
    for (let i = 1; i <= segments.length; i++) {
      entries.add(segments.slice(0, i).join("."));
    }
  }
  return entries;
}

/** freq → rank (higher = more frequent = higher priority; residents get
 *  the always-live band) + the downloads-domain bonus (downloads outrank
 *  every non-download regardless of cadence) — the TS mirror of
 *  _common/service_heartbeat.py FREQ_PRIORITY / RESIDENT_PRIORITY /
 *  derive_priority. The Python loader is authoritative at runtime; this
 *  only supplies the field when a tree file carries no explicit
 *  ``priority``. */
const RESIDENT_PRIORITY = 80;
const FREQ_PRIORITY: Record<string, number> = {
  daily: 70,
  weekly: 60,
  monthly: 50,
  quarterly: 40,
  semiannually: 30,
  annually: 25,
  once: 20,
  occasionally: 10,
  on_demand: 0,
};
const DOWNLOADS_PRIORITY_BONUS = 100;

export function deriveServicePriority(
  service: string,
  freq: string | null,
  isResident = false,
): number {
  const base = isResident
    ? RESIDENT_PRIORITY
    : FREQ_PRIORITY[freq ?? ""] ?? FREQ_PRIORITY.on_demand;
  return (
    base + (service.startsWith("downloads.") ? DOWNLOADS_PRIORITY_BONUS : 0)
  );
}

function normalizeServiceEntry(doc: unknown, service: string): ServiceConfigEntry {
  const d = (
    typeof doc === "object" && doc != null ? doc : {}
  ) as Partial<ServiceConfigEntry>;
  const isResident = d.is_resident === true;
  // A resident carries no freq (cadence does not apply — it always
  // lives); a task carries one, defaulting to on_demand.
  const freq =
    !isResident && typeof d.freq === "string" && d.freq !== ""
      ? d.freq
      : isResident
        ? null
        : DEFAULT_SERVICE_FREQ;
  return {
    service,
    max_parallel:
      typeof d.max_parallel === "number" &&
      Number.isInteger(d.max_parallel) &&
      d.max_parallel >= 1
        ? d.max_parallel
        : DEFAULT_MAX_PARALLEL,
    max_parallel_runs:
      typeof d.max_parallel_runs === "number" &&
      Number.isInteger(d.max_parallel_runs) &&
      d.max_parallel_runs >= 1
        ? d.max_parallel_runs
        : null,
    included_parallel_services: normalizeParallelServices(
      d.included_parallel_services,
    ),
    excluded_parallel_services: normalizeParallelServices(
      d.excluded_parallel_services,
    ),
    is_resident: isResident,
    freq,
    start_time:
      typeof d.start_time === "string" &&
      /^([01]\d|2[0-3]):([0-5]\d)$/.test(d.start_time)
        ? d.start_time
        : null,
    // Same segment charset as the parallel-services lists (a dotted
    // name — a service, a rooted prefix, or a bare tier name).
    dependent_prev_task: normalizeParallelServices(d.dependent_prev_task),
    priority:
      typeof d.priority === "number" &&
      Number.isInteger(d.priority) &&
      d.priority >= 0
        ? d.priority
        : deriveServicePriority(service, freq, isResident),
    schedule: typeof d.schedule === "string" ? d.schedule : null,
    notes: typeof d.notes === "string" ? d.notes : null,
    source_ref: typeof d.source_ref === "string" ? d.source_ref : "",
    updated_at: typeof d.updated_at === "string" ? d.updated_at : "",
  };
}

/** The default.json fallback entry, verbatim (service stays "default" —
 *  a pseudo-name; substitute per service on lookup). */
export function readDefaultServiceConfig(): ServiceConfigEntry {
  return normalizeServiceEntry(
    readJsonCached<unknown>(SERVICE_CONFIG_DEFAULT_PATH, {}),
    "default",
  );
}

/** The whole service-config inventory, one entry per tree file, sorted
 *  by service. Does NOT include the default.json fallback (read it via
 *  readDefaultServiceConfig / serviceConfigFor). */
export function readServiceConfig(): ServiceConfigEntry[] {
  return listServiceConfigFiles(SERVICE_CONFIG_DIR, SERVICE_CONFIG_DEFAULT_PATH)
    .map((file) =>
      normalizeServiceEntry(
        readJsonCached<unknown>(
          file,
          SERVICE_ENTRY_FALLBACK,
        ),
        serviceFromTreePath(SERVICE_CONFIG_DIR, file),
      ),
    )
    .sort((a, b) => a.service.localeCompare(b.service));
}

/** The default.json fallback entry under the REQUESTING service's name.
 *  default.json carries no ``priority`` of its own, so the fallback's
 *  rank RE-DERIVES for that service — a config-less ``downloads.*``
 *  service still ranks in the downloads band, same as the Python
 *  priority_for chain (which derives from the requesting service's name
 *  too). */
function defaultUnderService(service: string): ServiceConfigEntry {
  const def = readDefaultServiceConfig();
  return {
    ...def,
    service,
    priority: deriveServicePriority(service, def.freq, def.is_resident),
  };
}

/** One service's config entry: its own tree file when it has one, else
 *  the default.json fallback (cap 1, freq on_demand) under the service's
 *  name. */
export function serviceConfigFor(service: string): ServiceConfigEntry {
  const fallback = defaultUnderService(service);
  return normalizeServiceEntry(
    readJsonCached<unknown>(dottedServicePath(SERVICE_CONFIG_DIR, service), fallback),
    service,
  );
}

/** serviceConfigFor, FAIL-SOFT for unusable service names: a DB-derived
 *  name outside the dotted-prefix charset (a heartbeat row written from
 *  ``<stdin>`` — the ``__main__.__file__`` of a stdin-run script —
 *  500'd GET /api/monitor/stream on 2026-11-10) cannot map to a tree
 *  path, so it degrades to the default entry under its own name instead
 *  of throwing. Static-file lookups (catalog / inventory) never land
 *  here and keep serviceConfigFor's strictness. */
export function serviceConfigLooseFor(service: string): ServiceConfigEntry {
  try {
    return serviceConfigFor(service);
  } catch {
    return defaultUnderService(service);
  }
}

/** One service's concurrency cap: its tree entry's max_parallel
 *  (fallback entry included). */
export function maxParallelFor(service: string): number {
  return serviceConfigFor(service).max_parallel;
}

/** One service's in-service RUN cap: its tree entry's max_parallel_runs,
 *  or DEFAULT_MAX_PARALLEL_RUNS when the entry carries none. Only
 *  concurrent-safe daemons define the field; every other service gets
 *  the default and ignores it. */
export function maxParallelRunsFor(service: string): number {
  return serviceConfigFor(service).max_parallel_runs ?? DEFAULT_MAX_PARALLEL_RUNS;
}

// ---------------------------------------------------------------------------
//  external_request_config/ — the per-service tree
// ---------------------------------------------------------------------------

/** Service dotted name ↔ tree path within ``dir``: "downloads.stream.szse.price"
 *  ↔ downloads/stream/szse/price.json. Segments are validated on every use
 *  so a bad name throws instead of escaping the tree. */
function dottedServicePath(dir: string, service: string): string {
  const segments = service.split(".");
  if (
    !service ||
    segments.some((s) => !/^[A-Za-z0-9_-]+$/.test(s))
  ) {
    throw new Error(`[static-config] unusable service name: ${service}`);
  }
  return `${path.join(dir, ...segments)}.json`;
}

function serviceFromTreePath(dir: string, file: string): string {
  return path
    .relative(dir, file)
    .replace(/\.json$/, "")
    .split(path.sep)
    .join(".");
}

/** Recursively list the per-service *.json files under a tree (the
 *  root-level default.json fallback is NOT a service — excluded). */
function listServiceConfigFiles(
  dir: string,
  defaultPath: string,
): string[] {
  let entries: fs.Dirent[];
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return []; // no tree (yet) or unreadable → empty inventory
  }
  const files: string[] = [];
  for (const entry of entries) {
    const p = path.join(dir, entry.name);
    if (entry.isDirectory()) files.push(...listServiceConfigFiles(p, defaultPath));
    else if (entry.isFile() && entry.name.endsWith(".json") && p !== defaultPath) {
      files.push(p);
    }
  }
  return files;
}

function byServiceThenType(a: ExtRequestConfigRow, b: ExtRequestConfigRow): number {
  return (
    a.service.localeCompare(b.service) ||
    a.request_type.localeCompare(b.request_type)
  );
}

/** The whole external-request pacing inventory, concatenated from the
 *  per-service files and sorted by (service, request_type) — the retired
 *  table's ORDER BY. Does NOT include the default.json fallback (read it
 *  via readDefaultExtRequestConfig / extRequestConfigFor). */
export function readExternalRequestConfig(): ExtRequestConfigRow[] {
  const rows: ExtRequestConfigRow[] = [];
  for (const file of listServiceConfigFiles(
    EXT_REQUEST_CONFIG_DIR,
    EXT_REQUEST_DEFAULT_PATH,
  )) {
    rows.push(...readJsonCached<ExtRequestConfigRow[]>(file, []));
  }
  return rows.sort(byServiceThenType);
}

/** The default.json fallback rows, verbatim (service stays "default" —
 *  a pseudo-name; substitute per service on lookup). */
export function readDefaultExtRequestConfig(): ExtRequestConfigRow[] {
  return readJsonCached<ExtRequestConfigRow[]>(EXT_REQUEST_DEFAULT_PATH, []);
}

/** One service's request-config rows: its own file when it has one, else
 *  the default.json fallback cloned under the service's name (the
 *  repo-wide 60s anti-bot cooldown). The per-service lookup the UI (and,
 *  eventually, runtime consumers) ask. */
export function extRequestConfigFor(service: string): ExtRequestConfigRow[] {
  const own = dottedServicePath(EXT_REQUEST_CONFIG_DIR, service);
  try {
    if (fs.statSync(own).isFile()) {
      return readJsonCached<ExtRequestConfigRow[]>(own, []);
    }
  } catch {
    // fall through to the default
  }
  return readDefaultExtRequestConfig().map((r) => ({ ...r, service }));
}

/** Write external_request_config/ from a whole-inventory row list:
 *  rows are regrouped per service (each file re-sorted by request_type,
 *  written atomically), files of services no longer present are removed,
 *  and dirs their removal emptied are pruned. Callers editing one row:
 *  read, map, write — the write stamps nothing itself, so set updated_at
 *  on the rows you change. */
export function writeExternalRequestConfig(rows: ExtRequestConfigRow[]): void {
  const byService = new Map<string, ExtRequestConfigRow[]>();
  for (const row of rows) {
    if (row.service === "default") {
      throw new Error(
        "[static-config] service 'default' is the reserved fallback " +
          "pseudo-name — edit default.json directly instead",
      );
    }
    const list = byService.get(row.service);
    if (list) list.push(row);
    else byService.set(row.service, [row]);
  }
  for (const [service, svcRows] of byService) {
    writeJsonFile(
      dottedServicePath(EXT_REQUEST_CONFIG_DIR, service),
      svcRows.sort(byServiceThenType),
    );
  }
  const keep = new Set(byService.keys());
  for (const file of listServiceConfigFiles(EXT_REQUEST_CONFIG_DIR, EXT_REQUEST_DEFAULT_PATH)) {
    if (!keep.has(serviceFromTreePath(EXT_REQUEST_CONFIG_DIR, file))) fs.unlinkSync(file);
  }
  pruneEmptyDirs(EXT_REQUEST_CONFIG_DIR, EXT_REQUEST_CONFIG_DIR);
}

/** Write ONE service's rows into the external_request_config/ tree
 *  (read-modify-write of the whole inventory so ONLY that service's file
 *  changes): service "default" rewrites the root default.json fallback;
 *  any other service rewrites its own tree file, and an EMPTY row list
 *  REMOVES the service's file (so the default fallback applies again).
 *  Rows are written verbatim except for the (service, request_type)
 *  regrouping sort — callers stamp updated_at on what they change. */
export function writeExtRequestRowsFor(
  service: string,
  rows: ExtRequestConfigRow[],
): void {
  if (service === "default") {
    writeJsonFile(
      EXT_REQUEST_DEFAULT_PATH,
      [...rows].sort(byServiceThenType),
    );
    return;
  }
  const others = readExternalRequestConfig().filter((r) => r.service !== service);
  writeExternalRequestConfig([...others, ...rows]);
}

/** Write ONE service_config/ entry — its own tree file, or the root
 *  default.json fallback when service is "default". Stamps updated_at
 *  and writes the canonical shape atomically; returns the entry as
 *  written.
 *
 *  Keys the file carries that this model does NOT (eod_hour,
 *  resource_class, pausable, progress, stale_process_check … — the
 *  Python-only readers under _common/service_heartbeat.py) are carried
 *  over from the file as it stands: before 2026-12-13 a UI save rebuilt
 *  the file from the modelled keys alone and silently dropped every one
 *  of them. */
export function writeServiceConfigEntry(entry: ServiceConfigEntry): ServiceConfigEntry {
  const stamped: ServiceConfigEntry = {
    ...normalizeServiceEntry(entry, entry.service),
    updated_at: new Date().toISOString(),
  };
  const file =
    entry.service === "default"
      ? SERVICE_CONFIG_DEFAULT_PATH
      : dottedServicePath(SERVICE_CONFIG_DIR, entry.service);
  const onDisk = readJsonCached<Record<string, unknown>>(file, {});
  const unmodelled = Object.fromEntries(
    Object.entries(onDisk).filter(([key]) => !(key in stamped)),
  );
  writeJsonFile(file, { ...stamped, ...unmodelled });
  return stamped;
}

/** Remove ONE service's service_config/ tree file (the default.json
 *  fallback then applies to it). Returns false when the service had no
 *  file of its own. */
export function deleteServiceConfigEntry(service: string): boolean {
  if (service === "default") {
    throw new Error(
      "[static-config] the default.json fallback cannot be deleted — edit it instead",
    );
  }
  const file = dottedServicePath(SERVICE_CONFIG_DIR, service);
  try {
    fs.unlinkSync(file);
  } catch (err) {
    if ((err as { code?: string }).code === "ENOENT") return false;
    throw err;
  }
  pruneEmptyDirs(path.dirname(file), SERVICE_CONFIG_DIR);
  return true;
}

/** Remove now-empty dirs: everything below ``dir`` (deepest first), then
 *  ``dir`` itself and its empty ancestors up to (never including) the
 *  tree ``root``. */
function pruneEmptyDirs(dir: string, root: string): void {
  let entries: fs.Dirent[];
  try {
    entries = fs.readdirSync(dir, { withFileTypes: true });
  } catch {
    return;
  }
  for (const entry of entries) {
    if (entry.isDirectory()) pruneEmptyDirs(path.join(dir, entry.name), root);
  }
  let cur = dir;
  while (path.relative(root, cur) !== "") {
    try {
      if (fs.readdirSync(cur).length > 0) return;
      fs.rmdirSync(cur);
    } catch {
      return;
    }
    cur = path.dirname(cur);
  }
}

// ---------------------------------------------------------------------------
//  deep_agent_config — the deep agent's run limits (ONE file)
// ---------------------------------------------------------------------------

/** The deep-agent RUN LIMITS file — llm_agents/deep_agents/limits.py is
 *  the Python reader (fail-soft, per-run) and the authoritative default
 *  mirror; this section is the Config UI's read/write face over the same
 *  file. The keys mirror the RunLimits dataclass fields snake_case. */
const DEEP_AGENT_CONFIG_PATH = path.join(STATIC_CONFIG_DIR, "deep_agent_config.json");

export interface DeepAgentLimitsEntry {
  max_conversation_steps: number;
  min_conversation_steps: number;
  max_steps_cap: number;
  recursion_limit: number;
  run_timeout_sec: number;
  llm_request_timeout_sec: number;
  max_plan_nodes: number;
  max_delegated_steps: number;
  plan_repair_rounds: number;
  plan_proposal_batches: number;
  max_total_plan_steps: number;
  max_spawn_children: number;
  max_parallel_delegated_steps: number;
  max_concurrent_subagents: number;
  max_spawn_depth: number;
  /** Per spawned child's wall clock in seconds; null = unbounded. */
  subagent_timeout_sec: number | null;
  max_output_tokens: number;
  max_output_repairs: number;
  finding_max_chars: number;
  findings_block_max_chars: number;
  prompt_eager_rows: number;
  prompt_eager_chars: number;
  payload_guard_chars: number;
  payload_entry_max_chars: number;
  payload_preview_chars: number;
  payload_preview_items: number;
  tool_result_max_chars: number;
  /** The SUPERVISOR REPAIR LANE's knobs (supervisor/repair.py +
   *  poller.py — poll cadence, pause window, retry budgets, the
   *  rate-limit retry cooldown). */
  supervisor_poll_interval_sec: number;
  supervisor_repair_grace_sec: number;
  supervisor_max_node_retries: number;
  supervisor_max_repairs_per_run: number;
  supervisor_retry_throttle_sec: number;
  /** The CAP-CLASS RETRY LANE (supervisor/repair.py, 2026-11-15): a
   *  step-cap death with recorded real work re-runs once per run under
   *  the hop's clamp + bump steps (deliberately above max_steps_cap). */
  supervisor_cap_retries_per_run: number;
  supervisor_cap_retry_step_bump: number;
  notes: string | null;
  source_ref: string | null;
  updated_at: string;
}

/** The per-field (default, min, max) specs — MIRROR of
 *  limits.py::RunLimits.from_doc's bounds; keep the two in sync. */
const DEEP_AGENT_LIMITS_FIELDS: Array<{
  key: keyof Omit<DeepAgentLimitsEntry, "notes" | "source_ref" | "updated_at">;
  default: number | null;
  min: number;
  max: number | null;
}> = [
  { key: "max_conversation_steps", default: 40, min: 1, max: 1000 },
  { key: "min_conversation_steps", default: 4, min: 1, max: 64 },
  { key: "max_steps_cap", default: 32, min: 1, max: 1000 },
  { key: "recursion_limit", default: 160, min: 25, max: 100000 },
  { key: "run_timeout_sec", default: 18000, min: 60, max: null },
  { key: "llm_request_timeout_sec", default: 300, min: 5, max: null },
  { key: "max_plan_nodes", default: 12, min: 1, max: 200 },
  { key: "max_delegated_steps", default: 6, min: 0, max: 200 },
  { key: "plan_repair_rounds", default: 2, min: 0, max: 10 },
  { key: "plan_proposal_batches", default: 6, min: 1, max: 24 },
  { key: "max_total_plan_steps", default: 24, min: 1, max: 1000 },
  { key: "max_spawn_children", default: 8, min: 0, max: 200 },
  { key: "max_parallel_delegated_steps", default: 4, min: 1, max: 64 },
  { key: "max_concurrent_subagents", default: 4, min: 1, max: 64 },
  { key: "max_spawn_depth", default: 2, min: 0, max: 8 },
  { key: "subagent_timeout_sec", default: null, min: 1, max: null },
  { key: "max_output_tokens", default: 8192, min: 256, max: null },
  { key: "max_output_repairs", default: 1, min: 0, max: 5 },
  { key: "finding_max_chars", default: 1200, min: 50, max: null },
  { key: "findings_block_max_chars", default: 12000, min: 100, max: null },
  { key: "prompt_eager_rows", default: 4, min: 0, max: 100 },
  { key: "prompt_eager_chars", default: 4000, min: 0, max: null },
  { key: "payload_guard_chars", default: 16000, min: 0, max: null },
  { key: "payload_entry_max_chars", default: 4000, min: 200, max: null },
  { key: "payload_preview_chars", default: 800, min: 100, max: null },
  { key: "payload_preview_items", default: 3, min: 1, max: 50 },
  { key: "tool_result_max_chars", default: 20000, min: 500, max: null },
  { key: "supervisor_poll_interval_sec", default: 10, min: 2, max: 60 },
  { key: "supervisor_repair_grace_sec", default: 120, min: 0, max: 600 },
  { key: "supervisor_max_node_retries", default: 1, min: 0, max: 3 },
  { key: "supervisor_max_repairs_per_run", default: 2, min: 0, max: 6 },
  { key: "supervisor_retry_throttle_sec", default: 45, min: 0, max: 300 },
  { key: "supervisor_cap_retries_per_run", default: 1, min: 0, max: 4 },
  { key: "supervisor_cap_retry_step_bump", default: 16, min: 0, max: 64 },
];

/** JSON doc → sanitized limits entry: every numeric field must be a
 *  finite number inside its spec range, else that field falls back to
 *  its default (per-field, mirroring the Python reader — one bad key
 *  never discards the rest); subagent_timeout_sec accepts null
 *  (unbounded) or a positive number. Cross-field fixups hold: the step
 *  cap never sits under the floor, the findings block never under one
 *  finding. */
export function normalizeDeepAgentLimits(doc: unknown): DeepAgentLimitsEntry {
  const raw = (typeof doc === "object" && doc !== null ? doc : {}) as Record<string, unknown>;
  const entry = {} as DeepAgentLimitsEntry;
  for (const spec of DEEP_AGENT_LIMITS_FIELDS) {
    const value = raw[spec.key];
    if (spec.key === "subagent_timeout_sec") {
      entry.subagent_timeout_sec =
        value === null || value === undefined || value === ""
          ? null
          : typeof value === "number" && Number.isFinite(value) && value >= 1
            ? value
            : null;
      continue;
    }
    const fallback = spec.default as number;
    entry[spec.key] =
      typeof value === "number" && Number.isFinite(value)
        && value >= spec.min && (spec.max === null || value <= spec.max)
        ? value
        : fallback;
  }
  if (entry.max_steps_cap < entry.min_conversation_steps) {
    entry.max_steps_cap = entry.min_conversation_steps;
  }
  if (entry.findings_block_max_chars < entry.finding_max_chars) {
    entry.findings_block_max_chars = entry.finding_max_chars;
  }
  entry.notes = typeof raw.notes === "string" ? raw.notes : null;
  entry.source_ref = typeof raw.source_ref === "string" ? raw.source_ref : null;
  entry.updated_at = typeof raw.updated_at === "string" ? raw.updated_at : "";
  return entry;
}

/** The current deep-agent run limits (mtime-cached; defaults for a
 *  missing/unparseable file). The bridge's max_steps default reads
 *  this — the UI's Run Limits panel edits the same file. */
export function readDeepAgentLimits(): DeepAgentLimitsEntry {
  return normalizeDeepAgentLimits(
    readJsonCached<unknown>(DEEP_AGENT_CONFIG_PATH, {}),
  );
}

/** Write the deep-agent run limits — the ONE config file, canonical
 *  shape, updated_at stamped; returns the entry as written. */
export function writeDeepAgentLimits(
  entry: DeepAgentLimitsEntry,
): DeepAgentLimitsEntry {
  const stamped: DeepAgentLimitsEntry = {
    ...normalizeDeepAgentLimits(entry),
    updated_at: new Date().toISOString(),
  };
  writeJsonFile(DEEP_AGENT_CONFIG_PATH, stamped);
  return stamped;
}

// ---------------------------------------------------------------------------
//  Atomic write
// ---------------------------------------------------------------------------

function writeJsonFile(file: string, value: unknown): void {
  const body = JSON.stringify(value, null, 2) + "\n";
  fs.mkdirSync(path.dirname(file), { recursive: true });
  const tmp = `${file}.tmp-${process.pid}`;
  fs.writeFileSync(tmp, body, "utf-8");
  renameOver(tmp, file);
}

/** rename over an existing file, retrying the Windows transient: a
 *  concurrent reader / AV scan briefly holding the destination turns
 *  renameSync into EPERM (2026-10-10 round-trip test). Shared with
 *  sec-statics.service (same atomic-write mechanics). */
export function renameOver(tmp: string, file: string): void {
  for (let attempt = 0; ; attempt++) {
    try {
      fs.renameSync(tmp, file);
      return;
    } catch (err) {
      if ((err as { code?: string }).code !== "EPERM" || attempt >= 4) {
        throw err;
      }
      Atomics.wait(
        new Int32Array(new SharedArrayBuffer(4)), 0, 0, 50 * (attempt + 1),
      );
    }
  }
}
