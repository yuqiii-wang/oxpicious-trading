import { fetchJson, invalidateCacheForPrefix } from "./_cache";
import type {
  HoldersResponse,
  HolderReportsResponse,
  HolderEntityResponse,
  SectorNode,
} from "@shared/types";

/** Invalidate every cached /api/sec-holders* entry for one security code. */
export function invalidateSecHoldersCache(code: string): void {
  const qs = new URLSearchParams({ code }).toString();
  invalidateCacheForPrefix(`/api/sec-holders?${qs}`);
  invalidateCacheForPrefix(`/api/sec-holders/reports?${qs}`);
}

/** Fetch the holder rows for one security: its latest report date's
 *  top-N holder lists (stocks' 前十大股东, ETFs' 前十名份额持有人),
 *  grouped by list. With `date`: that report date's rows. */
export function fetchSecHolders(
  code: string,
  date?: string,
): Promise<HoldersResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (date) params.set("date", date);
  const qs = params.toString();
  return fetchJson<HoldersResponse>(`/api/sec-holders${qs ? `?${qs}` : ""}`);
}

/** Fetch the report dates that carry holder rows for a security (the
 *  date switcher feed; newest first). */
export function fetchSecHolderReports(
  code: string,
): Promise<HolderReportsResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  const qs = params.toString();
  return fetchJson<HolderReportsResponse>(
    `/api/sec-holders/reports${qs ? `?${qs}` : ""}`,
  );
}

/** Drop every cached holder-ENTITY response (the entity tree and the
 *  per-entity positions) — the Entity page's refresh. */
export function invalidateHolderEntitiesCache(): void {
  invalidateCacheForPrefix("/api/sec-holders/entity-tree");
  invalidateCacheForPrefix("/api/sec-holders/entity?");
}

/** Drop ONE entity's cached positions — every security-type scope of its
 *  URL (the Entity page's per-entity refresh). */
export function invalidateHolderEntityCache(holderId: string): void {
  invalidateCacheForPrefix(
    `/api/sec-holders/entity?holder_id=${encodeURIComponent(holderId)}`,
  );
}

/** The Entity page's security-type scope — its All | Stock | ETF filter.
 *  Undefined = stocks and ETFs. Narrows both the entity tree (an entity's
 *  "N held" counts that type alone) and its positions. */
export type HolderEntityScope = "etf" | "stock";

/** Fetch the holder entities' classification tree (L1 holder type → L2
 *  holder sub type → the entities as items, code = holder id). With
 *  `minSecurities`: only the entities holding positions in at least that
 *  many securities; with `scope`: of that security type alone. */
export function fetchHolderEntityTree(
  minSecurities: number,
  scope?: HolderEntityScope,
): Promise<SectorNode[]> {
  const params = new URLSearchParams({ min_securities: String(minSecurities) });
  if (scope) params.set("sec_type", scope);
  return fetchJson<SectorNode[]>(`/api/sec-holders/entity-tree?${params.toString()}`);
}

/** Fetch one holder entity's positions across securities over the report
 *  dates (holder id = the entity's normalized name): holding count,
 *  report-date close and their product per (security, report date). With
 *  `scope`: only that security type's positions. */
export function fetchHolderEntity(
  holderId: string,
  scope?: HolderEntityScope,
): Promise<HolderEntityResponse> {
  const params = new URLSearchParams({ holder_id: holderId });
  if (scope) params.set("sec_type", scope);
  return fetchJson<HolderEntityResponse>(`/api/sec-holders/entity?${params.toString()}`);
}
