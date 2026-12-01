import { fetchJson } from "./_cache";
import type {
  SectorNode,
  StrategyNode,
  MarketBetaChartResponse,
  IndustryCorrelationsResponse,
  IndustryCurveResponse,
} from "@shared/types";
import type { AnalysisRunResponse } from "./analysis-run";

// ---------------------------------------------------------------------------
//  Analysis Commons — Market Beta (member index values, rebased to 100)
//  TTL-only cache. NO analysis-table intermediary — the data is queried
//  directly from stats.index_basic_stats JOIN stats.sec_classification at
//  request time. The frontend rebases each member index to 100 at the start
//  of the displayed (zoom) window (scale-invariant comparison across indices
//  with different absolute price levels).
// ---------------------------------------------------------------------------
/** Themes tree (L1 sector → L2 industry) for the ThemeSelector.
 *  Built directly from stats.sec_classification (type='index'). Each
 *  industry's chip count = number of member indices in that industry.
 *  The optional `exchange` filter narrows the tree to the selected exchange
 *  group (PRIMARY/SS/SZ/BJ/HK/OVERSEAS) — mirroring the index-baseline themes
 *  endpoint. */
export function fetchMarketBetaThemes(
  exchange?: string | null,
): Promise<SectorNode[]> {
  const params = new URLSearchParams();
  if (exchange) params.set("exchange", exchange);
  const qs = params.toString();
  return fetchJson<SectorNode[]>(
    `/api/analysis/market-beta/themes${qs ? `?${qs}` : ""}`,
  );
}

export function fetchMarketBetaStrategyThemes(
  exchange?: string | null,
): Promise<StrategyNode[]> {
  const params = new URLSearchParams();
  if (exchange) params.set("exchange", exchange);
  const qs = params.toString();
  return fetchJson<StrategyNode[]>(
    `/api/analysis/market-beta/strategy-themes${qs ? `?${qs}` : ""}`,
  );
}

/**
 * Fetch per-index close time series for ONE industry. Returns one entry per
 * member index in the industry, each with its raw daily close series from
 * stats.index_basic_stats. The frontend rebases each to 100 at the start of
 * the visible (zoom) window.
 */
export function fetchMarketBetaChart(
  industryId: string,
): Promise<MarketBetaChartResponse> {
  const params = new URLSearchParams();
  if (industryId) params.set("industry_id", industryId);
  const qs = params.toString();
  return fetchJson<MarketBetaChartResponse>(
    `/api/analysis/market-beta/chart?${qs}`,
  );
}

/**
 * Fetch ONE industry's composite close curve (stats.industry_basic_stats
 * 'all' slice: the member indices' mean close rebased to 100 at history
 * start). The light read for a page that needs only the industry's own
 * curve (the News page's trend card) — no member-index series and no
 * benchmarks, unlike fetchMarketBetaChart.
 */
export function fetchIndustryCurve(
  industryId: string,
): Promise<IndustryCurveResponse> {
  const params = new URLSearchParams();
  if (industryId) params.set("industry_id", industryId);
  const qs = params.toString();
  return fetchJson<IndustryCurveResponse>(
    `/api/analysis/market-beta/industry-curve?${qs}`,
  );
}

/** Fetch chart data (close series) for a single index code. Used when an
 *  L3 index chip is clicked under a strategy/theme — strategy-primary
 *  indices may not have an industry_id classification. */
export function fetchMarketBetaChartByCode(
  code: string,
): Promise<MarketBetaChartResponse> {
  const params = new URLSearchParams();
  params.set("code", code);
  return fetchJson<MarketBetaChartResponse>(
    `/api/analysis/market-beta/chart-by-code?${params.toString()}`,
  );
}

/**
 * Fetch windowed pairwise correlation time series between selected
 * industries' MA curves of mean_close. Returns one row per (start_date,
 * pair) for every lexicographic (a<b) pair from `industryIds`, with
 * corr_ma20_20d / corr_ma60_60d / corr_ma252_252d (Pearson correlation of
 * the two industries' MA-W curves over the W trading days starting on
 * start_date; window starts every `interval` trading days). Drives the
 * expandable Correlation chart on the MarketBeta page — only
 * enabled when ≥2 industries are selected.
 *
 * `poolSize` selects the same-pool slice for both endpoints (cross-pool
 * comparisons are not materialized). Defaults to 'all'.
 */
export function fetchIndustryCorrelations(
  industryIds: string[],
  poolSize: "all" | "small" | "mid" | "large" = "all",
): Promise<IndustryCorrelationsResponse> {
  const params = new URLSearchParams();
  if (industryIds.length > 0) params.set("industry_ids", industryIds.join(","));
  params.set("pool_size", poolSize);
  const qs = params.toString();
  return fetchJson<IndustryCorrelationsResponse>(
    `/api/analysis/industry-correlations?${qs}`,
  );
}

// ---------------------------------------------------------------------------
//  Correlation refresh trigger.
//
//  POST /api/analysis/industry-correlations/run spawns
//  `python -m analysis.market_beta.corr --industry ... --code ...`
//  (filtered recompute + upsert for the chosen industries; codes are
//  resolved to industry_ids Python-side) via the shared py-runner and
//  waits for it to finish. Drives the refresh button on the Pairwise
//  Correlation chart. Deduped by a fixed process-id-tag — poll
//  fetchAnalysisRunStatus([INDUSTRY_CORR_RUN_TAG]) for the spinning state.
// ---------------------------------------------------------------------------
/** Fixed process-id-tag for UI-triggered industry-corr refresh runs —
 *  must match the server-side INDUSTRY_CORR_RUN_TAG. */
export const INDUSTRY_CORR_RUN_TAG = "analysis-run:industry_corr";

/** Trigger a filtered corr recompute + upsert for the chosen data.
 *  Resolves when the run finishes (or is deduped — already_running).
 *  Never throws; failures surface as { success: false, stderr_tail }. */
export async function runIndustryCorrelationsRefresh(
  industryIds: ReadonlyArray<string>,
  codes: ReadonlyArray<string>,
): Promise<AnalysisRunResponse> {
  try {
    const res = await fetch("/api/analysis/industry-correlations/run", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        industry_ids: [...industryIds],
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

// ---------------------------------------------------------------------------
//  Analysis Commons — Market Participation (whole-market turnover /
//  SSE share / advance-decline breadth; analysis.market_participation)
// ---------------------------------------------------------------------------

/** One market-participation day row (numbers arrive as strings from the
 *  pg wire for NUMERIC columns; the option builder maps them). */
export interface MarketParticipationDay {
  date: string;
  total_trading_amount: string | null;
  ss_trading_amount: string | null;
  sz_trading_amount: string | null;
  total_amt_vs_ma5: string | null;
  total_amt_vs_ma20: string | null;
  total_amt_vs_ma60: string | null;
  total_amt_pct_rank_252: string | null;
  ss_share: string | null;
  ss_share_ma5: string | null;
  ss_share_ma20: string | null;
  ss_share_ma60: string | null;
  ss_share_vs_ma20_pp: string | null;
  ss_share_slope20_pp: string | null;
  adv_count: number | null;
  dec_count: number | null;
  flat_count: number | null;
  ad_ratio: string | null;
  median_pct_change: string | null;
  mean_pct_change: string | null;
  ad_ratio_ma5: string | null;
  ad_ratio_ma20: string | null;
  ad_ratio_pct_rank_252: string | null;
}

/** Latest `days` trading days of market participation (oldest first),
 *  driving the Market Beta page's Market Participation panel. */
export function fetchMarketParticipation(
  days = 260,
): Promise<MarketParticipationDay[]> {
  return fetchJson<MarketParticipationDay[]>(
    `/api/analysis/market-beta/participation?days=${days}`,
  );
}
