/**
 * Analysis Commons — Holiday / weekend study (analysis.holiday_study,
 * built weekly). The readers behind the Commons page
 * /analysis/commons/holiday: the (sec_type, scope) slices the study
 * holds, the latest session's position in the holiday calendar, the
 * closure profiles (weekend / short holiday / long holiday, each side
 * by session offset), every public-holiday event's measured windows and
 * the per-session series. Endpoints rely on the LRU TTL cache only (the
 * study table is recomputed offline by the weekly Python pipeline).
 */
import { fetchJson } from "./_cache";
import type {
  HolidayEventsResponse,
  HolidayOverviewResponse,
  HolidayProfileResponse,
  HolidayScope,
  HolidayScopesResponse,
  HolidaySessionsResponse,
} from "@shared/types";

/** The sec_types the endpoints accept (the pipeline's SEC_TYPE_SOURCES;
 *  the weekly tier populates index — the full universe — and stock —
 *  the important stocks). */
export type HolidaySecType = "etf" | "index" | "stock";

function scopeQuery(
  secType: HolidaySecType = "index",
  scope: HolidayScope = "all",
): string {
  const params = new URLSearchParams();
  params.set("sec_type", secType);
  params.set("scope", scope);
  return params.toString();
}

/** The (sec_type, scope) slices the study table holds. */
export function fetchHolidayScopes(): Promise<HolidayScopesResponse> {
  return fetchJson<HolidayScopesResponse>("/api/analysis/holiday/scopes");
}

/** The latest studied session's position in the holiday calendar, with
 *  the next and the previous public-holiday event. */
export function fetchHolidayOverview(
  secType: HolidaySecType = "index",
  scope: HolidayScope = "all",
): Promise<HolidayOverviewResponse> {
  return fetchJson<HolidayOverviewResponse>(
    `/api/analysis/holiday/overview?${scopeQuery(secType, scope)}`,
  );
}

/** The closure profiles — each (closure class, side, session offset)
 *  bucket aggregated over its sessions: the cross-sectional median
 *  return's median / mean / win rate, the share of codes up / down, and
 *  the turnover gap to the prior-20-session mean. */
export function fetchHolidayProfile(
  secType: HolidaySecType = "index",
  scope: HolidayScope = "all",
): Promise<HolidayProfileResponse> {
  return fetchJson<HolidayProfileResponse>(
    `/api/analysis/holiday/profile?${scopeQuery(secType, scope)}`,
  );
}

/** Every public-holiday event with the slice's measured five-session
 *  windows on each side. */
export function fetchHolidayEvents(
  secType: HolidaySecType = "index",
  scope: HolidayScope = "all",
): Promise<HolidayEventsResponse> {
  return fetchJson<HolidayEventsResponse>(
    `/api/analysis/holiday/events?${scopeQuery(secType, scope)}`,
  );
}

/** One slice's per-session series with each session's holiday
 *  position. */
export function fetchHolidaySessions(
  secType: HolidaySecType = "index",
  scope: HolidayScope = "all",
): Promise<HolidaySessionsResponse> {
  return fetchJson<HolidaySessionsResponse>(
    `/api/analysis/holiday/sessions?${scopeQuery(secType, scope)}`,
  );
}
