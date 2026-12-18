// ---------------------------------------------------------------------------
//  Analysis Signals — Trends & Regimes page (the /analysis/signals/
//  trend-regimes UI).
//
//  The page DESCRIBES THE DAY SIGNAL META (2026-12-14, the tier renamed
//  from "metadata" 2026-12-16): modelled on Short-Term Movs — the RULES
//  sit above the chart, every rule has a day-state SERIES off its
//  UNDERLYING (an existing store imported verbatim — never recomputed),
//  the STATE-RUN HISTORY sits below it. Read-only — no parameter input,
//  no trigger, no forecast. The rule layer is
//  analysis_signals.trend_regimes_rules (populated by
//  analysis.analysis_signals.trend_regimes — documents only); served
//  through /api/analysis/signals/trend-regimes/*. The page's nav trees
//  ride the shared MA-Spread universe endpoints (analysis-ma-spread.ts):
//  the alignment rule's underlying store IS analysis.mov_ave_spreads_detail.
// ---------------------------------------------------------------------------
import { fetchJson } from "./_cache";
import type {
  TrendRegimesRulesResponse,
  TrendRegimesSecType,
  TrendRegimesSeriesResponse,
} from "@shared/types";

const TREND_REGIMES_API = "/api/analysis/signals/trend-regimes";

/** Every rule of one security, all trend-regime types — the rules panel
 *  (already type-filtered by the host) + the type picker's options, each
 *  with the evidence read off its underlying's stored day states. */
export function fetchTrendRegimesRules(
  secType: TrendRegimesSecType,
  code: string,
): Promise<TrendRegimesRulesResponse> {
  const params = new URLSearchParams({ sec_type: secType, code });
  return fetchJson<TrendRegimesRulesResponse>(
    `${TREND_REGIMES_API}/rules?${params.toString()}`,
  );
}

/** One day-state series per rule of the picked trend-regime type (the
 *  chart's lanes + the state-run history below) — points oldest first,
 *  runs newest first. */
export function fetchTrendRegimesSeries(
  secType: TrendRegimesSecType,
  code: string,
  trendRegimeType: string,
): Promise<TrendRegimesSeriesResponse> {
  const params = new URLSearchParams({
    sec_type: secType,
    code,
    trend_regime_type: trendRegimeType,
  });
  return fetchJson<TrendRegimesSeriesResponse>(
    `${TREND_REGIMES_API}/series?${params.toString()}`,
  );
}
