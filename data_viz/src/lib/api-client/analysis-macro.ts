/**
 * Analysis Composites "Macro" card (analysis.macro_analytics → the
 * analysis.macro_* tables). The endpoints behind
 * /analysis/composites/macro. All rely on the LRU TTL cache only (no version
 * check — the analysis schema is recomputed by the Python pipeline); page
 * refresh invalidates the whole "/api/analysis/macro/" prefix.
 */
import { fetchJson } from "./_cache";
import type {
  MacroChannelExposureResponse,
  MacroCrossSectionResponse,
  MacroMarketBreadthResponse,
  MacroMarketDailyResponse,
  MacroMarketRegimeResponse,
  MacroOvernightBucketsResponse,
  MacroOvernightPassthroughResponse,
  MacroPolicyEventsResponse,
  MacroStateDependenceResponse,
  MacroTransmissionChainResponse,
} from "@shared/types";

/** One index's overnight pass-through series (隔夜外盘传导) + its two
 *  frontiers: last_date (the series' last row) and source_last_date (the
 *  latest date the index's bars could build). The query string IS the
 *  cache key, so each index keeps its own TTL entry. */
export function fetchMacroOvernightPassthrough(
  code: string,
): Promise<MacroOvernightPassthroughResponse> {
  const params = new URLSearchParams();
  params.set("code", code);
  return fetchJson<MacroOvernightPassthroughResponse>(
    `/api/analysis/macro/overnight-passthrough?${params.toString()}`,
  );
}

/** One index's response per size band of the overnight S&P 500 move
 *  (外盘隔夜分档), expanding over its whole history. */
export function fetchMacroOvernightBuckets(
  code: string,
): Promise<MacroOvernightBucketsResponse> {
  const params = new URLSearchParams();
  params.set("code", code);
  return fetchJson<MacroOvernightBucketsResponse>(
    `/api/analysis/macro/overnight-buckets?${params.toString()}`,
  );
}

/** The US → CN transmission regime per calendar half-year (外盘传导机制):
 *  the cross-index medians of the within-period pass-through. */
export function fetchMacroMarketRegime(): Promise<MacroMarketRegimeResponse> {
  return fetchJson<MacroMarketRegimeResponse>("/api/analysis/macro/market-regime");
}

/** The daily US / global moves into each ChinaBond curve date with the CN
 *  rates answers and the rates / gold / silver pass-through. */
export function fetchMacroMarketDaily(): Promise<MacroMarketDailyResponse> {
  return fetchJson<MacroMarketDailyResponse>("/api/analysis/macro/market-daily");
}

/** The 7D OMO policy-rate steps with the CGB 10Y / CN equity answers. */
export function fetchMacroPolicyEvents(): Promise<MacroPolicyEventsResponse> {
  return fetchJson<MacroPolicyEventsResponse>("/api/analysis/macro/policy-events");
}

/** The URL of a per-index macro endpoint — the query string IS the cache
 *  key, so each index keeps its own TTL entry. */
function withCode(path: string, code: string): string {
  const params = new URLSearchParams();
  params.set("code", code);
  return `/api/analysis/macro/${path}?${params.toString()}`;
}

/** One index's transmission chain (外盘传导链): US night → open gap →
 *  session → close → next day, each link's corr / slope over its history. */
export function fetchMacroTransmissionChain(
  code: string,
): Promise<MacroTransmissionChainResponse> {
  return fetchJson<MacroTransmissionChainResponse>(withCode("transmission-chain", code));
}

/** Each overnight driver's channel into one index (外盘传导渠道): the corr
 *  with its open / its close and the open link's sign stability. */
export function fetchMacroChannelExposure(
  code: string,
): Promise<MacroChannelExposureResponse> {
  return fetchJson<MacroChannelExposureResponse>(withCode("channel-exposure", code));
}

/** One index's pass-through per CN-side state known at the open
 *  (外盘传导的状态依赖): trend, 20-session run, turnover, volatility. */
export function fetchMacroStateDependence(
  code: string,
): Promise<MacroStateDependenceResponse> {
  return fetchJson<MacroStateDependenceResponse>(withCode("state-dependence", code));
}

/** Every index's latest expanding pass-through (外盘暴露面): who carries
 *  the US night. */
export function fetchMacroCrossSection(): Promise<MacroCrossSectionResponse> {
  return fetchJson<MacroCrossSectionResponse>("/api/analysis/macro/cross-section");
}

/** Per size band of the US night, the share of the index universe opening
 *  / closing in its direction (外盘传导广度). */
export function fetchMacroMarketBreadth(): Promise<MacroMarketBreadthResponse> {
  return fetchJson<MacroMarketBreadthResponse>("/api/analysis/macro/market-breadth");
}
