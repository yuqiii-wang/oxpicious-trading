/**
 * API client for the Rise/Fall Asymmetry composite — reads
 * analysis_composites.rise_fall_daily / rise_fall_legs /
 * rise_fall_reliefs beside the sec_type's own close series.
 */
import { fetchJson } from "./_cache";
import type { AnalysisRunResponse } from "./analysis-run";
import type {
  RiseFallCodesPage,
  RiseFallDailyResponse,
  RiseFallLegsResponse,
  RiseFallReliefsResponse,
  RiseFallSecType,
} from "@shared/types";

// ---------------------------------------------------------------------------
//  GET daily — one security's per-day trailing-window gauges.
// ---------------------------------------------------------------------------
export function fetchRiseFallDaily(
  secType: RiseFallSecType,
  code: string,
  days = 504,
): Promise<RiseFallDailyResponse> {
  const params = new URLSearchParams({
    sec_type: secType,
    code,
    days: String(days),
  });
  return fetchJson<RiseFallDailyResponse>(
    `/api/analysis/rise-fall/daily?${params.toString()}`,
  );
}

// ---------------------------------------------------------------------------
//  GET legs — one security's zigzag legs in the window.
// ---------------------------------------------------------------------------
export function fetchRiseFallLegs(
  secType: RiseFallSecType,
  code: string,
  days = 504,
): Promise<RiseFallLegsResponse> {
  const params = new URLSearchParams({
    sec_type: secType,
    code,
    days: String(days),
  });
  return fetchJson<RiseFallLegsResponse>(
    `/api/analysis/rise-fall/legs?${params.toString()}`,
  );
}

// ---------------------------------------------------------------------------
//  GET reliefs — one security's relief moves inside legs.
// ---------------------------------------------------------------------------
export function fetchRiseFallReliefs(
  secType: RiseFallSecType,
  code: string,
  days = 504,
): Promise<RiseFallReliefsResponse> {
  const params = new URLSearchParams({
    sec_type: secType,
    code,
    days: String(days),
  });
  return fetchJson<RiseFallReliefsResponse>(
    `/api/analysis/rise-fall/reliefs?${params.toString()}`,
  );
}

// ---------------------------------------------------------------------------
//  GET close — the sec_type's own price series for the legs chart.
// ---------------------------------------------------------------------------
export function fetchRiseFallClose(
  secType: RiseFallSecType,
  code: string,
  days = 504,
): Promise<{ sec_type: RiseFallSecType; code: string; close: { date: string; close: number }[] }> {
  const params = new URLSearchParams({
    sec_type: secType,
    code,
    days: String(days),
  });
  return fetchJson(
    `/api/analysis/rise-fall/close?${params.toString()}`,
  );
}

// ---------------------------------------------------------------------------
//  GET codes — the cross-code snapshot (server-paginated, 20/page).
// ---------------------------------------------------------------------------
export function fetchRiseFallCodes(
  secType: RiseFallSecType,
  page = 1,
  pageSize = 20,
): Promise<RiseFallCodesPage> {
  const params = new URLSearchParams({
    sec_type: secType,
    page: String(page),
    page_size: String(pageSize),
  });
  return fetchJson<RiseFallCodesPage>(
    `/api/analysis/rise-fall/codes?${params.toString()}`,
  );
}

// ---------------------------------------------------------------------------
//  Refresh trigger.
//
//  POST /api/analysis/rise-fall/run spawns `python -m
//  analysis.analysis_composites --rf-only --sec-type <st> [--codes ...]`
//  via the shared py-runner and waits for it to finish. Drives the
//  refresh button on the Composites → Rise/Fall Asymmetry page. Deduped
//  by a fixed process-id-tag — poll
//  fetchAnalysisRunStatus([RISE_FALL_RUN_TAG]) for the spinner.
// ---------------------------------------------------------------------------
/** Fixed process-id-tag for UI-triggered rise/fall refresh runs — must
 *  match the server-side RISE_FALL_RUN_TAG. */
export const RISE_FALL_RUN_TAG = "analysis-run:rise_fall";

/** Trigger a rise/fall recompute for the given scope. Resolves when the
 *  run finishes (or is deduped — already_running). Never throws;
 *  failures surface as { success: false, stderr_tail }. */
export async function runRiseFallRefresh(
  secType: RiseFallSecType,
  codes: ReadonlyArray<string>,
): Promise<AnalysisRunResponse> {
  try {
    const res = await fetch("/api/analysis/rise-fall/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        sec_type: secType,
        codes: [...codes],
      }),
    });
    if (!res.ok) {
      return { success: false, stderr_tail: `HTTP ${res.status}` };
    }
    return (await res.json()) as AnalysisRunResponse;
  } catch (e) {
    return { success: false, stderr_tail: String(e) };
  }
}
