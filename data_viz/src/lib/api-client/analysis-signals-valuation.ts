// ---------------------------------------------------------------------------
//  Analysis Signals — Valuation page (the /analysis/signals/valuation UI).
//
//  Modelled on Short-Term Movs: the RULES sit above the chart, every rule
//  has a VALUATION CURVE, the PERFORMANCE HISTORY sits below it. Read-only
//  — the page carries NO parameter input (the forward-extremes evaluation
//  adapts none; the rules ship none as a start). Backed by
//  analysis_signals.{valuation, valuation_rules, valuation_performance}
//  (populated by analysis.analysis_signals.valuation); served through
//  /api/analysis/signals/valuation/* (migrated 2026-12-08 — the shared
//  PE ∪ Dividends universe endpoints stay on /api/analysis/valuation/*).
// ---------------------------------------------------------------------------
import { fetchJson } from "./_cache";
import type {
  ValuationCurvesResponse,
  ValuationPerformanceResponse,
  ValuationRulesResponse,
  ValuationSecType,
} from "@shared/types";

const SIGNALS_VALUATION_API = "/api/analysis/signals/valuation";

/** Every rule of one security, all valuation types — the rules panel
 *  (already type-filtered by the host) + the type picker's options. */
export function fetchValuationRules(
  secType: ValuationSecType,
  code: string,
): Promise<ValuationRulesResponse> {
  const params = new URLSearchParams({ sec_type: secType, code });
  return fetchJson<ValuationRulesResponse>(
    `${SIGNALS_VALUATION_API}/rules?${params.toString()}`,
  );
}

/** One curve per rule of the picked valuation type (several rules under
 *  a type = several curves) — the chart. */
export function fetchValuationCurves(
  secType: ValuationSecType,
  code: string,
  valuationType: string,
): Promise<ValuationCurvesResponse> {
  const params = new URLSearchParams({
    sec_type: secType,
    code,
    valuation_type: valuationType,
  });
  return fetchJson<ValuationCurvesResponse>(
    `${SIGNALS_VALUATION_API}/curves?${params.toString()}`,
  );
}

/** The performance history of the picked valuation type's rules (the
 *  dated evaluation snapshots, newest first; empty until an evaluation
 *  runs). */
export function fetchValuationPerformance(
  secType: ValuationSecType,
  code: string,
  valuationType: string,
): Promise<ValuationPerformanceResponse> {
  const params = new URLSearchParams({
    sec_type: secType,
    code,
    valuation_type: valuationType,
  });
  return fetchJson<ValuationPerformanceResponse>(
    `${SIGNALS_VALUATION_API}/performance?${params.toString()}`,
  );
}
