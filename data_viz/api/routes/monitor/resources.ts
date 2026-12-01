/**
 * GET /stream/resources — ONE service's resource TREND: its self-sampled
 * CPU / RAM / VRAM history (monitor.service_resource_audit — a row per
 * heartbeat beat, written by _common/service_metrics.py inside every
 * registered process), oldest first, behind the Service Monitor rows'
 * resource-trend chart. Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import { HttpError, intParam, strParam, wrapAsync } from "../../lib/http.js";
import {
  getReadPool,
} from "../../services/infra/db.service.js";
import { renderSqlView } from "@api/lib/sql-views";
import { type HostResource, parseHostSample } from "./_shared.js";

const router = Router();

interface ResourceRow {
  sampled_at: Date;
  pid: number;
  cpu_pct: number | null;
  rss_bytes: number | null;
  vram_bytes: number | null;
  /** The beat window's HIGH-WATER MARKS (sampled every 5s in memory —
   *  null on rows written before the peak columns existed). */
  rss_peak_bytes: number | null;
  vram_peak_bytes: number | null;
  /** Non-null ONLY on the host reporter's own samples. */
  host_sample: unknown;
}

/** One resource sample on the wire — mirrors the UI's ResourceSample. */
interface ResourceEntry {
  sampledAt: string;
  pid: number;
  cpuPct: number | null;
  rssBytes: number | null;
  vramBytes: number | null;
  rssPeakBytes: number | null;
  vramPeakBytes: number | null;
  host: HostResource | null;
}

// The widest window a caller may ask for — a year (independent of the
// audit's retention: the reporter trims at DEFAULT_RETAIN_DAYS, so an
// older window simply returns less).
const MAX_WINDOW_MS = 365 * 24 * 3600_000;
const MAX_SINCE_AGE_MS = MAX_WINDOW_MS;

function toEntry(r: ResourceRow): ResourceEntry {
  return {
    sampledAt: r.sampled_at.toISOString(),
    pid: r.pid,
    cpuPct: r.cpu_pct,
    rssBytes: r.rss_bytes,
    vramBytes: r.vram_bytes,
    rssPeakBytes: r.rss_peak_bytes,
    vramPeakBytes: r.vram_peak_bytes,
    host: r.host_sample == null ? null : parseHostSample(r.host_sample, r.sampled_at)?.host ?? null,
  };
}

/** GET /api/monitor/stream/resources?service=...[&hours=24 | &since=ISO]
 *  — the resource trend of ONE service. The window is trailing
 *  (`hours`, default 24, clamped 1-168 — a resident's last day) or
 *  explicit (`since`, an ISO timestamp — a stopped pipeline's last run,
 *  which may sit further back than any trailing window; rejected past a
 *  year). `limit` caps the rows, newest kept (a sample lands per beat,
 *  so 24h ≈ 1440 rows); a window holding more than `limit` samples is
 *  answered with `truncated: true` (one extra row is read to tell). */
router.get("/stream/resources", wrapAsync(async (req: Request, res: Response) => {
  const service = strParam(req, "service", { required: true });
  const hours = intParam(req, "hours", { default: 24, clamp: [1, 168] }) ?? 24;
  const limit = intParam(req, "limit", { default: 2000, clamp: [1, 5000] }) ?? 2000;
  const sinceRaw = strParam(req, "since");
  const nowMs = Date.now();
  let sinceMs: number = nowMs - hours * 3600_000;
  if (sinceRaw !== undefined) {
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
    "data_viz/api/routes/monitor/stream_resources",
    { service, since: new Date(sinceMs).toISOString(), limit: limit + 1 },
  );
  const rows = await pool.query<ResourceRow>(sql, params);
  const truncated = rows.rows.length > limit;
  const kept = truncated ? rows.rows.slice(rows.rows.length - limit) : rows.rows;
  res.json({
    success: true,
    service,
    since: new Date(sinceMs).toISOString(),
    hours: Math.round(((nowMs - sinceMs) / 3600_000) * 10) / 10,
    truncated,
    samples: kept.map(toEntry),
  });
}));

export default router;
