import { fetchJson } from "./_cache";
import type {
  DebtCreditResponse,
  DebtCdsResponse,
  DebtDailyResponse,
  PbocOmaResponse,
} from "@shared/types";

export function fetchDebtDaily(
  startDate?: string | null,
  endDate?: string | null,
): Promise<DebtDailyResponse> {
  const params = new URLSearchParams();
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const qs = params.toString();
  return fetchJson<DebtDailyResponse>(`/api/debt${qs ? `?${qs}` : ""}`);
}

/**
 * ChinaBond credit curves — one family's rating curves at one tenor.
 * The full query string IS the cache key, so each family/tenor toggle
 * keeps its own TTL entry; page refresh invalidates the whole
 * "/api/debt/credit" prefix.
 */
export function fetchDebtCredit(
  curveFamily: string,
  tenor?: string,
): Promise<DebtCreditResponse> {
  const params = new URLSearchParams();
  params.set("curve_family", curveFamily);
  if (tenor) params.set("tenor", tenor);
  return fetchJson<DebtCreditResponse>(`/api/debt/credit?${params.toString()}`);
}

/**
 * ChinaMoney CDS indexes — one index's full published term structure.
 * The query string IS the cache key, so each index toggle keeps its own
 * TTL entry; page refresh invalidates the "/api/debt/cds" prefix.
 */
export function fetchDebtCds(index: string): Promise<DebtCdsResponse> {
  const params = new URLSearchParams();
  params.set("index", index);
  return fetchJson<DebtCdsResponse>(`/api/debt/cds?${params.toString()}`);
}

/** PBoC Open Market Announcements — small dataset, no date filter (TTL-only cache). */
export function fetchPbocOmaAnnouncements(): Promise<PbocOmaResponse> {
  return fetchJson<PbocOmaResponse>(`/api/debt/oma`);
}
