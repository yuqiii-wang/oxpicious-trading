import { fetchJson } from "./_cache";
import type { MacroDailyResponse, SectorNode } from "@shared/types";

export function fetchMacroDaily(
  startDate?: string | null,
  endDate?: string | null,
): Promise<MacroDailyResponse> {
  const params = new URLSearchParams();
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const qs = params.toString();
  return fetchJson<MacroDailyResponse>(`/api/macro${qs ? `?${qs}` : ""}`);
}

/** The classification nav's macro-mode tree (L1 macro scope → L2 asset
 *  class → the series items) off stats.macro_classification — the
 *  MACRO_NAV_SOURCE's endpoint. */
export function fetchMacroThemes(): Promise<SectorNode[]> {
  return fetchJson<SectorNode[]>(`/api/macro/themes`);
}

