import { fetchJson } from "./_cache";
import type {
  UsIndexDailyResponse,
  UsTreasuryDailyResponse,
} from "@shared/types";

/** US Treasury daily par yield curve — date-grain, full history or a
 *  date range (the full query string IS the TTL cache key). */
export function fetchUsTreasuryDaily(
  startDate?: string | null,
  endDate?: string | null,
): Promise<UsTreasuryDailyResponse> {
  const params = new URLSearchParams();
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const qs = params.toString();
  return fetchJson<UsTreasuryDailyResponse>(`/api/usmacro${qs ? `?${qs}` : ""}`);
}

/** US equity index daily bars — the closed three-code set (or one code
 *  via *code*), (code, date)-grain. */
export function fetchUsIndexDaily(
  code?: string | null,
  startDate?: string | null,
  endDate?: string | null,
): Promise<UsIndexDailyResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const qs = params.toString();
  return fetchJson<UsIndexDailyResponse>(`/api/usmacro/index${qs ? `?${qs}` : ""}`);
}
