import { fetchJson } from "./_cache";
import type {
  SectorNode,
  StrategyNode,
  MovAveSpreadCodesResponse,
  MovAveSpreadChartResponse,
  MovAveSpreadChartPairsResponse,
  MovAveSpreadChartEmaResponse,
  MovAveSpreadChartSharedResponse,
  MovAveSpreadExtrasResponse,
  MovAveSpreadMetric,
  MovAveSpreadMoneyFlowGroup,
  MovAveSpreadRsiPeriodsResponse,
  MaSpreadSecType,
} from "@shared/types";

// ---------------------------------------------------------------------------
//  Analysis Commons — MA-Spread (ETF + Index)
//  All endpoints require an `sec_type` query param ('etf' | 'index' |
//  'stock') and rely on the LRU TTL cache only (no version check; the
//  analysis schema is recomputed offline by analyze_mov_ave_spread.py).
// ---------------------------------------------------------------------------
export function fetchMovAveSpreadCodes(
  secType: MaSpreadSecType,
  exchange?: string | null,
): Promise<MovAveSpreadCodesResponse> {
  const params = new URLSearchParams();
  if (secType) params.set("sec_type", secType);
  if (exchange) params.set("exchange", exchange);
  const qs = params.toString();
  return fetchJson<MovAveSpreadCodesResponse>(
    `/api/analysis/mov-ave-spread/codes${qs ? `?${qs}` : ""}`,
  );
}

/** Themes tree (L1 sector → L2 industry → items) for the ThemeSelector.
 *  Only includes codes that have rows in analysis.mov_ave_spreads_detail.
 *  When `exchange` is set, the tree is filtered at the backend via
 *  matchesExchange() so cross-border securities (HK/Overseas) are excluded
 *  unless explicitly selected. */
export function fetchMovAveSpreadThemes(
  secType: MaSpreadSecType,
  exchange?: string | null,
): Promise<SectorNode[]> {
  const params = new URLSearchParams();
  if (secType) params.set("sec_type", secType);
  if (exchange) params.set("exchange", exchange);
  const qs = params.toString();
  return fetchJson<SectorNode[]>(
    `/api/analysis/mov-ave-spread/themes${qs ? `?${qs}` : ""}`,
  );
}

export function fetchMovAveSpreadStrategyThemes(
  secType: MaSpreadSecType,
  exchange?: string | null,
): Promise<StrategyNode[]> {
  const params = new URLSearchParams();
  if (secType) params.set("sec_type", secType);
  if (exchange) params.set("exchange", exchange);
  const qs = params.toString();
  return fetchJson<StrategyNode[]>(
    `/api/analysis/mov-ave-spread/strategy-themes${qs ? `?${qs}` : ""}`,
  );
}

export function fetchMovAveSpreadChart(
  code: string,
  secType: MaSpreadSecType,
): Promise<MovAveSpreadChartResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  const qs = params.toString();
  return fetchJson<MovAveSpreadChartResponse>(
    `/api/analysis/mov-ave-spread/chart${qs ? `?${qs}` : ""}`,
  );
}

/**
 * Chart BLOCKS — per-table async loads. The panel fires all three in
 * parallel and renders as soon as the REQUIRED pairs block lands (the
 * default Price/MA5 chart + MA chips); the ema block populates the EMA chip
 * grid and the shared block feeds the tooltip metrics when they arrive.
 */
export function fetchMovAveSpreadChartPairs(
  code: string,
  secType: MaSpreadSecType,
): Promise<MovAveSpreadChartPairsResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  const qs = params.toString();
  return fetchJson<MovAveSpreadChartPairsResponse>(
    `/api/analysis/mov-ave-spread/chart/pairs${qs ? `?${qs}` : ""}`,
  );
}

export function fetchMovAveSpreadChartEma(
  code: string,
  secType: MaSpreadSecType,
): Promise<MovAveSpreadChartEmaResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  const qs = params.toString();
  return fetchJson<MovAveSpreadChartEmaResponse>(
    `/api/analysis/mov-ave-spread/chart/ema${qs ? `?${qs}` : ""}`,
  );
}

export function fetchMovAveSpreadChartShared(
  code: string,
  secType: MaSpreadSecType,
): Promise<MovAveSpreadChartSharedResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  const qs = params.toString();
  return fetchJson<MovAveSpreadChartSharedResponse>(
    `/api/analysis/mov-ave-spread/chart/shared${qs ? `?${qs}` : ""}`,
  );
}

/** On-demand metric groups for the MA-Spread panel. Each group feeds one
 *  control section (amt → Amt/MA chips, ohlc → Roof/Floor Trendlines,
 *  streaks → High/Low Streaks, pxvol → Px-Vol States) and is fetched the
 *  first time one of its buttons is picked. */
export function fetchMovAveSpreadExtras(
  code: string,
  secType: MaSpreadSecType,
  metrics: MovAveSpreadMetric[],
): Promise<MovAveSpreadExtrasResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  if (metrics.length > 0) params.set("metrics", metrics.join(","));
  const qs = params.toString();
  return fetchJson<MovAveSpreadExtrasResponse>(
    `/api/analysis/mov-ave-spread/extras${qs ? `?${qs}` : ""}`,
  );
}

/** The code's money-flow indicator series (VWAP / MFI / CMF / A-D over
 *  analysis.mov_ave_money_flow — the whole history, the UI slices via
 *  dataZoom) + the per-family availability verdict: which of the four
 *  families the security's OHLCV inputs can compute and, for the rest,
 *  why (the Short-Term Movs signal pick's disabled buttons). The
 *  "money_flow" extras group on its own — one request serves the pick
 *  state and every family's trigger-source chart. Resolves undefined
 *  while the server build predates the group. */
export async function fetchMovAveSpreadMoneyFlow(
  code: string,
  secType: MaSpreadSecType,
): Promise<MovAveSpreadMoneyFlowGroup | undefined> {
  const resp = await fetchMovAveSpreadExtras(code, secType, ["money_flow"]);
  return resp.moneyFlow;
}

/** The code's RSI history-rank PERIODS under the incremental period
 *  counter — the RSI Trends section's "periods" unit mode. The pct is a
 *  target in period units against the code's business-day count (the
 *  counter widens the day threshold 5% at a time until both sides reach
 *  it); `windows` is the picked windows in FILL order (the first
 *  window's periods take their dates, the later ones fill the others).
 *  pct and fill order are part of the count, so either change
 *  refetches. */
export function fetchMovAveSpreadRsiPeriods(
  code: string,
  secType: MaSpreadSecType,
  pct: number,
  windows: readonly number[],
): Promise<MovAveSpreadRsiPeriodsResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  params.set("pct", String(pct));
  params.set("windows", windows.join(","));
  return fetchJson<MovAveSpreadRsiPeriodsResponse>(
    `/api/analysis/mov-ave-spread/rsi-periods?${params.toString()}`,
  );
}
