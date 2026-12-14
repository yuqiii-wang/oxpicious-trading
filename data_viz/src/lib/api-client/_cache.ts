/**
 * Shared cache infrastructure for the API client.
 *
 * Caching strategy (version-aware):
 *   1. Responses are cached by URL in an LRU cache (TTL = 10 min safety net).
 *   2. Before returning a cached entry, the client asks the backend for the
 *      latest (MAX) date of the corresponding data source via
 *      /api/cache/latest-dates (itself cached for 30s to avoid hammering DB).
 *   3. If the DB's latest date is newer than what the cached response holds,
 *      the cache is bypassed and fresh data is fetched.
 *   4. If the dates match (or the request is a historical filter whose
 *      end_date predates the DB max), the cached payload is reused.
 *
 * Endpoints without a date in their response (themes, underlyings list,
 * intraday-5min) skip the version check and rely on the TTL only.
 */
import { LruCache } from "@/lib/lru-cache";
import { fetchJsonWithRetry, type FetchRetryOptions } from "./_retry";
import type {
  LatestDatesResponse,
  DebtDailyResponse,
  OptionsCombinedResponse,
  OptionsSnapshotRowsResponse,
  OptionsSnapshotAxesResponse,
  OptionsSkewDailyResponse,
  OptionsOiDailyResponse,
  OptionsOiCellsResponse,
  OptionsExpiryMetaResponse,
  OptionsMoneynessSeriesResponse,
  EtfOhlcvResponse,
  EtfMarginCombinedResponse,
  IndexInfo,
  IndexCombinedResponse,
  SecCompositionResponse,
  LinkedEtfsResponse,
  StockCombinedResponse,
  SecBaselineResponse,
  IntradayMovementsResponse,
} from "@shared/types";

// Module-level cache singleton: 200 entries, 10-minute TTL (safety net).
// 200 (up from 100): the per-plot options endpoints add many URLs
// (snapshot per date, oi-cells per expiry-cohort selection).
const apiCache = new LruCache<unknown>(200, 10 * 60 * 1000);

// ---------------------------------------------------------------------------
//  Version cache — /api/cache/latest-dates is fetched at most once per 30s.
// ---------------------------------------------------------------------------
const VERSION_TTL_MS = 30_000;
let _versionCache: { value: LatestDatesResponse; expiresAt: number } | null = null;

/**
 * Manual cache invalidation — call after destructive operations or when the
 * user explicitly wants fresh data (e.g. a "Refresh" button).
 *
 * Three flavors:
 *   • clearApiCache()              — wipes everything (use sparingly).
 *   • invalidateCacheForUrl(url)   — removes one exact URL (use for plot-level
 *                                     refresh where one endpoint = one plot).
 *   • invalidateCacheForPrefix(p)  — removes all URLs starting with `p` (use
 *                                     for page-level refresh where one logical
 *                                     "page" maps to multiple endpoints that
 *                                     share a common route prefix, e.g.
 *                                     "/api/debt").
 *
 * All three also clear the version cache so the next fetch re-checks the
 * DB's latest date instead of trusting the stale 30s snapshot.
 */
export function clearApiCache(): void {
  apiCache.clear();
  _versionCache = null;
}

export function invalidateCacheForUrl(url: string): void {
  apiCache.delete(url);
  _versionCache = null;
}

export function invalidateCacheForPrefix(prefix: string): void {
  apiCache.deletePrefix(prefix);
  _versionCache = null;
}

/**
 * Prime one URL's cache with a value the caller already holds — the
 * response of a WRITE whose body IS the GET's payload (a save endpoint
 * answering with the resulting resource). The next read of the URL is
 * served from it: the UI shows the write's own outcome instead of a
 * re-read that could land ahead of the replica (plain reads ride the
 * lag-gated replica — db.service routeRead). The version cache is left
 * alone: the value is newer than anything it would be compared against.
 */
export function primeApiCache(url: string, value: unknown): void {
  apiCache.set(url, value);
}

/**
 * Raw fetch — retry + per-endpoint timeout are handled by the shared
 * _retry layer (transient failures only; see _retry.ts for the policy).
 */
async function fetchJsonUncached<T>(url: string, opts?: FetchRetryOptions): Promise<T> {
  return fetchJsonWithRetry<T>(url, opts);
}

// ---------------------------------------------------------------------------
//  URL → data source mapping for version checks.
//  Returns null for endpoints that have no date in their response (themes,
//  underlyings list, intraday-5min) — these rely on the TTL cache only.
// ---------------------------------------------------------------------------
function mapUrlToSource(url: string): keyof LatestDatesResponse | null {
  if (url.startsWith("/api/debt"))               return "debt";
  if (url.startsWith("/api/sec-composition"))             return "sec_composition";
  if (url.startsWith("/api/index/list"))         return "index_daily";
  if (url.startsWith("/api/index/combined"))     return "index_daily";
  if (url.startsWith("/api/etf-margin/combined"))         return "etf_margin";
  if (url.startsWith("/api/szse-options/combined"))       return "options";
  if (url.startsWith("/api/szse-options/etf-ohlcv"))      return "etf_margin";
  // per-plot options endpoints — same "options" data source for version checks
  if (url.startsWith("/api/szse-options/dates"))             return "options";
  if (url.startsWith("/api/szse-options/snapshot-rows"))     return "options";
  if (url.startsWith("/api/szse-options/snapshot-axes"))     return "options";
  if (url.startsWith("/api/szse-options/skew-daily"))         return "options";
  if (url.startsWith("/api/szse-options/oi-daily"))          return "options";
  if (url.startsWith("/api/szse-options/oi-cells"))          return "options";
  if (url.startsWith("/api/szse-options/expiry-meta"))       return "options";
  if (url.startsWith("/api/szse-options/oi-moneyness-series")) return "options";
  if (url.startsWith("/api/stock/combined"))     return "stock_daily";
  // Shared baseline bundle — version-checks against the sec_type's own
  // source (the sec_type query param picks the row tables underneath).
  if (url.startsWith("/api/sec-baseline")) {
    const m = /[?&]sec_type=(index|etf|stock)\b/.exec(url);
    if (!m) return null;
    return m[1] === "index" ? "index_daily" : m[1] === "etf" ? "etf_margin" : "stock_daily";
  }
  if (url.startsWith("/api/live-data/intraday-movements")) return "intraday_movements";
  // No date in response — TTL only:
  // /api/etf-margin/themes, /api/szse-options/underlyings,
  // /api/index/themes, /api/index/strategy-themes,
  // /api/index/intraday-5min, /api/stock/themes,
  // /api/stock/dividends (rarely-changing lifetime events),
  // /api/analysis/** (offline-recomputed analysis schema)
  return null;
}

/**
 * Extract the latest date from a cached response (the max date the UI
 * currently holds for this data).  Returns "" if the response has no
 * date field or is empty.
 */
function extractLatestDate(url: string, data: unknown): string {
  try {
    if (url.startsWith("/api/debt")) {
      return (data as DebtDailyResponse)?.maxDate ?? "";
    }
    // Order matters: the linked-etfs sub-route must be checked BEFORE the
    // broader /api/sec-composition prefix (linked-etfs returns etfs[].latest_date,
    // not a top-level snapshot_date).
    if (url.startsWith("/api/sec-composition/linked-etfs")) {
      const etfs = (data as LinkedEtfsResponse)?.etfs ?? [];
      return etfs.reduce((max, e) => (e.latest_date > max ? e.latest_date : max), "");
    }
    if (url.startsWith("/api/sec-composition")) {
      return (data as SecCompositionResponse)?.snapshot_date ?? "";
    }
    if (url.startsWith("/api/index/list")) {
      const indices = (data as IndexInfo[]) ?? [];
      return indices.reduce((max, i) => (i.last_date > max ? i.last_date : max), "");
    }
    if (url.startsWith("/api/index/combined")) {
      const dates = (data as IndexCombinedResponse)?.dates ?? [];
      return dates.length ? dates[dates.length - 1] : "";
    }
    if (url.startsWith("/api/etf-margin/combined")) {
      const dates = (data as EtfMarginCombinedResponse)?.dates ?? [];
      return dates.length ? dates[dates.length - 1] : "";
    }
    if (url.startsWith("/api/szse-options/combined")) {
      const dates = (data as OptionsCombinedResponse)?.dates ?? [];
      return dates.length ? dates[dates.length - 1] : "";
    }
    if (url.startsWith("/api/szse-options/dates")) {
      const dates = (data as { dates?: string[] })?.dates ?? [];
      return dates.length ? dates[dates.length - 1] : "";
    }
    if (url.startsWith("/api/szse-options/snapshot-axes")) {
      // No per-row dates — the service anchors the version with latest_date.
      return (data as OptionsSnapshotAxesResponse)?.latest_date ?? "";
    }
    if (url.startsWith("/api/szse-options/snapshot-rows")) {
      const rows = (data as OptionsSnapshotRowsResponse)?.rows ?? [];
      return rows.reduce((max, r) => (r.date > max ? r.date : max), "");
    }
    if (url.startsWith("/api/szse-options/skew-daily")) {
      const rows = (data as OptionsSkewDailyResponse)?.rows ?? [];
      return rows.reduce((max, r) => (r.date > max ? r.date : max), "");
    }
    if (url.startsWith("/api/szse-options/oi-daily")) {
      const spot = (data as OptionsOiDailyResponse)?.spot ?? [];
      return spot.length ? spot[spot.length - 1].date : "";
    }
    if (url.startsWith("/api/szse-options/oi-cells")) {
      const cells = (data as OptionsOiCellsResponse)?.cells ?? [];
      return cells.length ? cells[cells.length - 1].date : "";
    }
    if (url.startsWith("/api/szse-options/expiry-meta")) {
      const markers = (data as OptionsExpiryMetaResponse)?.markers ?? [];
      return markers.reduce((max, m) => (m.last_date > max ? m.last_date : max), "");
    }
    if (url.startsWith("/api/szse-options/oi-moneyness-series")) {
      const spot = (data as OptionsMoneynessSeriesResponse)?.spot ?? [];
      return spot.length ? spot[spot.length - 1].date : "";
    }
    if (url.startsWith("/api/szse-options/etf-ohlcv")) {
      const dates = (data as EtfOhlcvResponse)?.dates ?? [];
      return dates.length ? dates[dates.length - 1] : "";
    }
    if (url.startsWith("/api/stock/combined")) {
      const dates = (data as StockCombinedResponse)?.dates ?? [];
      return dates.length ? dates[dates.length - 1] : "";
    }
    if (url.startsWith("/api/sec-baseline")) {
      // Shared baseline bundle — the sec_type-matching bundle's last row
      // (all three bundle shapes carry rows[].date).
      const rows = (data as SecBaselineResponse | null)?.bundle?.rows ?? [];
      return rows.length ? rows[rows.length - 1].date : "";
    }
    if (url.startsWith("/api/live-data/intraday-movements")) {
      return (data as IntradayMovementsResponse)?.date ?? "";
    }
  } catch {
    // ignore — treat as no date
  }
  return "";
}

/** Extract the end_date query param from a URL (returns null if absent). */
function extractEndDateParam(url: string): string | null {
  const idx = url.indexOf("end_date=");
  if (idx < 0) return null;
  const start = idx + "end_date=".length;
  const end = url.indexOf("&", start);
  const val = end < 0 ? url.slice(start) : url.slice(start, end);
  return val || null;
}

/**
 * Fetch the latest-dates payload (cached for 30s).  Falls back gracefully —
 * if the request fails, callers treat the version as unknown and use cache.
 */
async function fetchLatestDates(): Promise<LatestDatesResponse | null> {
  if (_versionCache && Date.now() < _versionCache.expiresAt) {
    return _versionCache.value;
  }
  try {
    const value = await fetchJsonUncached<LatestDatesResponse>("/api/cache/latest-dates");
    _versionCache = { value, expiresAt: Date.now() + VERSION_TTL_MS };
    return value;
  } catch {
    return null; // version check unavailable → use cache
  }
}

/**
 * Decide whether a cached entry should be refreshed.
 *
 * Returns true (refresh) when the DB has a newer latest date than what the
 * cached response holds.  Returns false (use cache) when:
 *   - the endpoint has no version tracking (null source), or
 *   - the version check is unavailable (backend error), or
 *   - the request is a historical filter (end_date < DB max → frozen), or
 *   - the cached latest date >= DB latest date (UI is up-to-date).
 */
async function shouldRefreshCache(url: string, cachedData: unknown): Promise<boolean> {
  const source = mapUrlToSource(url);
  if (!source) return false;

  const latest = await fetchLatestDates();
  if (!latest) return false; // version check unavailable → use cache

  const dbMax = latest[source] ?? "";
  if (!dbMax) return false; // DB empty → use cache

  // Historical filter: if the request explicitly asked for data up to a
  // past end_date, the filtered range is frozen — no new rows can appear.
  const endDate = extractEndDateParam(url);
  if (endDate && endDate < dbMax) return false;

  const cachedMax = extractLatestDate(url, cachedData);
  if (cachedMax && cachedMax >= dbMax) return false; // UI is up-to-date

  return true; // DB has newer data → refresh
}

/**
 * Cached fetch — returns the cached payload if it is still fresh (version
 * check passes), otherwise performs the network request and stores the
 * result.
 * In-flight requests are de-duplicated so concurrent callers share a single
 * fetch (avoids stampedes when multiple components mount at once).
 * Network failures are retried with backoff and a per-endpoint timeout
 * (see ./_retry) — callers can override via `opts`.
 */
const inflight = new Map<string, Promise<unknown>>();

export async function fetchJson<T>(url: string, opts?: FetchRetryOptions): Promise<T> {
  const cached = apiCache.get(url);
  if (cached !== undefined) {
    const refresh = await shouldRefreshCache(url, cached);
    if (!refresh) {
      return cached as T;
    }
    // DB has newer data → fall through to fetch fresh
  }
  const existing = inflight.get(url);
  if (existing) {
    return existing as Promise<T>;
  }
  const p = fetchJsonUncached<T>(url, opts)
    .then((value) => {
      apiCache.set(url, value);
      return value;
    })
    .finally(() => {
      inflight.delete(url);
    });
  inflight.set(url, p);
  return p;
}
