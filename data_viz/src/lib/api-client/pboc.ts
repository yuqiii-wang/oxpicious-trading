import { fetchJson } from "./_cache";
import type { PbocMonthlyResponse } from "@shared/types";

/** PBoC monthly statistics — month-end grain (社会融资规模 increment +
 *  stock, money & credit, official reserve assets, overseas RMB asset
 *  holdings), full history or a date range (the full query string IS the
 *  TTL cache key). */
export function fetchPbocStats(
  startDate?: string | null,
  endDate?: string | null,
): Promise<PbocMonthlyResponse> {
  const params = new URLSearchParams();
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const qs = params.toString();
  return fetchJson<PbocMonthlyResponse>(`/api/pboc/stats${qs ? `?${qs}` : ""}`);
}
