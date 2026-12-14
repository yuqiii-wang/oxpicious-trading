/**
 * Analysis "Options" page — the options statistical-guide readers
 * (/api/analysis/options/*, 2026-12-09). The tables are built by the
 * analysis.options pipeline into the analysis schema and surface through
 * the analysis API area — NOT the dataviz /api/szse-options market surface
 * (see the dataviz-vs-analysis skill).
 */
import { fetchJson } from "./_cache";
import type {
  VolIndexStatsResponse,
  WallGexStatsResponse,
  StrikeProfileResponse,
} from "@shared/types";

/** Vol-index statistics (the VIX statistical guide: VIX3M twin, term
 *  ratio, realized vol / VRP, z-scores, percentile rank) — omit
 *  `underlying` for all. */
export function fetchOptionsVolIndexStats(
  underlying?: string | null,
  startDate?: string | null,
  endDate?: string | null,
): Promise<VolIndexStatsResponse> {
  const params = new URLSearchParams();
  if (underlying) params.set("underlying", underlying);
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const qs = params.toString();
  return fetchJson<VolIndexStatsResponse>(
    `/api/analysis/options/vol-index-stats${qs ? `?${qs}` : ""}`,
  );
}

/** Daily option-wall + gamma-exposure headline (call / put wall strikes,
 *  distances, OI change, net GEX, gamma pin) — omit `underlying` for all. */
export function fetchOptionsWallGexStats(
  underlying?: string | null,
  startDate?: string | null,
  endDate?: string | null,
): Promise<WallGexStatsResponse> {
  const params = new URLSearchParams();
  if (underlying) params.set("underlying", underlying);
  if (startDate) params.set("start_date", startDate);
  if (endDate) params.set("end_date", endDate);
  const qs = params.toString();
  return fetchJson<WallGexStatsResponse>(
    `/api/analysis/options/wall-gex-stats${qs ? `?${qs}` : ""}`,
  );
}

/** Per-strike OI-wall / GEX profile of one underlying on one session. */
export function fetchOptionsStrikeProfile(
  underlying: string,
  date: string,
): Promise<StrikeProfileResponse> {
  const params = new URLSearchParams();
  params.set("underlying", underlying);
  params.set("date", date);
  return fetchJson<StrikeProfileResponse>(
    `/api/analysis/options/strike-profile?${params.toString()}`,
  );
}
