/**
 * GET /computer — the Computer tab's feed: the WSL/Linux host's hardware
 * TREND (monitor.host_health) + the cache-watermark trigger's state per
 * sample, oldest first. `mode` picks the slice: `intraday` (default —
 * the resident's per-pass samples, one per ~60s) or `archive` (the
 * maintainer's computed daily aggregates — one row per UTC day x host,
 * database/host_health_archive.py's rollup; extends the window past the
 * intraday 90d retention). Reads the replica. Full route docs:
 * see index.ts.
 */

import { Router, type Request, type Response } from "express";
import { HttpError, intParam, strParam, wrapAsync } from "../../lib/http.js";
import { getReadPool } from "../../services/infra/db.service.js";
import { renderSqlView, sqlFrag } from "@api/lib/sql-views";
import { labelDecodeSql } from "../../services/infra/label-codes.js";

const router = Router();

interface HostHealthRow {
  sampled_at: Date;
  host: string;
  mode: number;
  is_archive: boolean;
  mem_total_bytes: number;
  mem_free_bytes: number | null;
  mem_available_bytes: number | null;
  mem_cached_bytes: number | null;
  mem_anon_bytes: number | null;
  mem_shmem_bytes: number | null;
  mem_slab_reclaimable_bytes: number | null;
  swap_total_bytes: number | null;
  swap_free_bytes: number | null;
  non_free_pct: number | null;
  cpu_count: number | null;
  cpu_pct: number | null;
  cpu_iowait_pct: number | null;
  load1: number | null;
  load5: number | null;
  load15: number | null;
  disk_root_used_bytes: number | null;
  disk_root_total_bytes: number | null;
  disk_root_avail_bytes: number | null;
  disk_e_used_bytes: number | null;
  disk_e_total_bytes: number | null;
  disk_e_avail_bytes: number | null;
  disk_c_used_bytes: number | null;
  disk_c_total_bytes: number | null;
  disk_c_avail_bytes: number | null;
  disk_read_bps: number | null;
  disk_write_bps: number | null;
  watchdog_state: number | null;
  watchdog_state_label: string | null;
  watchdog: unknown;
}

/** One hardware sample on the wire — mirrors the UI's ComputerSample. */
interface ComputerEntry {
  sampledAt: string;
  host: string;
  /** Sample mode: 0 intraday | 1 archive (static.label_dim
   *  'host_health_mode'; the entry's `isArchive` is the filter twin). */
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
  watchdog: Record<string, unknown> | null;
}

function toEntry(r: HostHealthRow): ComputerEntry {
  return {
    sampledAt: r.sampled_at.toISOString(),
    host: r.host,
    mode: r.mode,
    isArchive: r.is_archive,
    memTotalBytes: r.mem_total_bytes,
    memFreeBytes: r.mem_free_bytes,
    memAvailableBytes: r.mem_available_bytes,
    memCachedBytes: r.mem_cached_bytes,
    memAnonBytes: r.mem_anon_bytes,
    memShmemBytes: r.mem_shmem_bytes,
    memSlabReclaimableBytes: r.mem_slab_reclaimable_bytes,
    swapTotalBytes: r.swap_total_bytes,
    swapFreeBytes: r.swap_free_bytes,
    nonFreePct: r.non_free_pct,
    cpuCount: r.cpu_count,
    cpuPct: r.cpu_pct,
    cpuIowaitPct: r.cpu_iowait_pct,
    load1: r.load1,
    load5: r.load5,
    load15: r.load15,
    diskRootUsedBytes: r.disk_root_used_bytes,
    diskRootTotalBytes: r.disk_root_total_bytes,
    diskRootAvailBytes: r.disk_root_avail_bytes,
    diskEUsedBytes: r.disk_e_used_bytes,
    diskETotalBytes: r.disk_e_total_bytes,
    diskEAvailBytes: r.disk_e_avail_bytes,
    diskCUsedBytes: r.disk_c_used_bytes,
    diskCTotalBytes: r.disk_c_total_bytes,
    diskCAvailBytes: r.disk_c_avail_bytes,
    diskReadBps: r.disk_read_bps,
    diskWriteBps: r.disk_write_bps,
    watchdogState: r.watchdog_state,
    watchdogStateLabel: r.watchdog_state_label,
    watchdog:
      typeof r.watchdog === "object" && r.watchdog !== null
        ? (r.watchdog as Record<string, unknown>)
        : null,
  };
}

// The widest window a caller may ask for — a year (independent of the
// sampler's retention: rows older than --retain-days are gone, so an
// older window simply returns less).
const MAX_SINCE_AGE_MS = 365 * 24 * 3600_000;
// The archive slice's fixed look-back: archive rows are NEVER purged
// (one row/day/host is the long-term history), so a year of daily
// points is the view — rows older simply sit beyond this window.
const ARCHIVE_WINDOW_MS = 366 * 24 * 3600_000;

/** GET /api/monitor/computer?host=wsl&mode=intraday|archive
 *    [&hours=24 | &since=ISO][&limit=2000]
 *  — the host's hardware trend. `mode=intraday` (default): the resident's
 *  per-pass samples over a trailing window (`hours`, default 24, clamped
 *  1-168 — 168h = the full 7-day intraday retention) unless `since` (ISO,
 *  rejected past a year) is given — `since` REPLACES `hours`.
 *  `mode=archive`: the maintainer's daily aggregates over a FIXED 366d
 *  look-back (`hours`/`since` are ignored — one point per day).
 *  `limit` caps the rows, newest kept (intraday: a sample lands per ~60s
 *  pass, so 24h ≈ 1440 rows; archive: ≤ 92); a window holding more is
 *  answered with `truncated: true`. */
router.get("/computer", wrapAsync(async (req: Request, res: Response) => {
  const host = strParam(req, "host") ?? "wsl";
  const modeRaw = strParam(req, "mode") ?? "intraday";
  if (modeRaw !== "intraday" && modeRaw !== "archive") {
    throw new HttpError(
      400, "INVALID_PARAM",
      `query param 'mode' must be intraday | archive, got '${modeRaw}'`);
  }
  const isArchive = modeRaw === "archive";
  const hours = intParam(req, "hours", { default: 24, clamp: [1, 168] }) ?? 24;
  const limit = intParam(req, "limit", { default: 2000, clamp: [1, 5000] }) ?? 2000;
  const sinceRaw = strParam(req, "since");
  const nowMs = Date.now();
  let sinceMs: number = nowMs - (isArchive ? ARCHIVE_WINDOW_MS : hours * 3600_000);
  if (sinceRaw !== undefined && !isArchive) {
    const parsed = Date.parse(sinceRaw);
    if (!Number.isFinite(parsed)) {
      throw new HttpError(
        400,
        "INVALID_PARAM",
        `query param 'since' must be an ISO timestamp, got '${sinceRaw}'`,
      );
    }
    if (nowMs - parsed > MAX_SINCE_AGE_MS) {
      throw new HttpError(
        400,
        "INVALID_PARAM",
        `query param 'since' is older than 365 days, got '${sinceRaw}'`,
      );
    }
    sinceMs = Math.min(parsed, nowMs);
  }
  const pool = getReadPool();
  // One row past the limit tells a truncated window apart (the view
  // keeps the NEWEST rows, oldest-first output: the surplus is first).
  const { sql, params } = renderSqlView(
    "data_viz/api/routes/monitor/computer_health",
    {
      host,
      since: new Date(sinceMs).toISOString(),
      limit: limit + 1,
      is_archive: isArchive,
      watchdog_state_label: sqlFrag(
        labelDecodeSql("cache_watchdog_state", "watchdog_state"),
      ),
    },
  );
  const rows = await pool.query<HostHealthRow>(sql, params);
  const truncated = rows.rows.length > limit;
  const kept = truncated ? rows.rows.slice(rows.rows.length - limit) : rows.rows;
  res.json({
    success: true,
    host,
    mode: modeRaw,
    since: new Date(sinceMs).toISOString(),
    hours: Math.round(((nowMs - sinceMs) / 3600_000) * 10) / 10,
    truncated,
    samples: kept.map(toEntry),
  });
}));

export default router;
