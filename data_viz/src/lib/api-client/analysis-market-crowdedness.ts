/**
 * Analysis Commons — Market Crowdedness (indices + composite industries).
 * The nav/codes/chart endpoints behind the Commons page
 * /analysis/commons/market-crowdedness. analysis.market_crowdedness is
 * built by analysis.market_crowdedness (IMPLEMENTATION PLACEHOLDER — the
 * chart returns empty rows until the pipeline lands), while the nav/codes
 * universe is the FULL classification (see the service's _shared.ts).
 * Endpoints require a `sec_type` query param ('index' | 'industry') and
 * rely on the LRU TTL cache only (no version check; the analysis schema
 * is recomputed offline by the Python build script).
 */
import { fetchJson } from "./_cache";
import type {
  SectorNode,
  StrategyNode,
  MarketCrowdednessSecType,
  MarketCrowdednessCodesResponse,
  MarketCrowdednessChartResponse,
  MarketCrowdednessHotTechResponse,
  MarketCrowdednessHotYearsResponse,
  SmallCapRotationResponse,
} from "@shared/types";

/** Themes tree (L1 sector → L2 industry → items) for SecClassificationNav
 *  — the FULL classification universe, not data-restricted. */
export function fetchMarketCrowdednessThemes(
  secType: MarketCrowdednessSecType,
  exchange?: string | null,
): Promise<SectorNode[]> {
  const params = new URLSearchParams();
  if (secType) params.set("sec_type", secType);
  if (exchange) params.set("exchange", exchange);
  const qs = params.toString();
  return fetchJson<SectorNode[]>(
    `/api/analysis/market-crowdedness/themes${qs ? `?${qs}` : ""}`,
  );
}

/** Parallel L1 strategy → L2 theme tree (RIGHT column). */
export function fetchMarketCrowdednessStrategyThemes(
  secType: MarketCrowdednessSecType,
  exchange?: string | null,
): Promise<StrategyNode[]> {
  const params = new URLSearchParams();
  if (secType) params.set("sec_type", secType);
  if (exchange) params.set("exchange", exchange);
  const qs = params.toString();
  return fetchJson<StrategyNode[]>(
    `/api/analysis/market-crowdedness/strategy-themes${qs ? `?${qs}` : ""}`,
  );
}

/** Codes list (code, name) of the full universe — the SecCodesPageShell
 *  fetcher (the shell filters client-side by the nav selection). */
export function fetchMarketCrowdednessCodes(
  secType: MarketCrowdednessSecType,
  exchange?: string | null,
): Promise<MarketCrowdednessCodesResponse> {
  const params = new URLSearchParams();
  if (secType) params.set("sec_type", secType);
  if (exchange) params.set("exchange", exchange);
  const qs = params.toString();
  return fetchJson<MarketCrowdednessCodesResponse>(
    `/api/analysis/market-crowdedness/codes${qs ? `?${qs}` : ""}`,
  );
}

/** One security's daily crowdedness curve — the rolling metric by
 *  default; with hotYear (a calendar year, e.g. 2025) the YEAR-PINNED
 *  variant instead (the hot basket frozen to that year's roster across
 *  the whole history). */
export function fetchMarketCrowdednessChart(
  code: string,
  secType: MarketCrowdednessSecType,
  hotYear?: number | null,
): Promise<MarketCrowdednessChartResponse> {
  const params = new URLSearchParams();
  params.set("code", code);
  params.set("sec_type", secType);
  if (hotYear != null) params.set("hot_year", String(hotYear));
  return fetchJson<MarketCrowdednessChartResponse>(
    `/api/analysis/market-crowdedness/chart?${params.toString()}`,
  );
}

/** The year-pinned hot-set variants available for one security (years,
 *  newest first) — the panel dropdown source. */
export function fetchMarketCrowdednessHotYears(
  code: string,
  secType: MarketCrowdednessSecType,
): Promise<MarketCrowdednessHotYearsResponse> {
  const params = new URLSearchParams();
  params.set("code", code);
  params.set("sec_type", secType);
  return fetchJson<MarketCrowdednessHotYearsResponse>(
    `/api/analysis/market-crowdedness/hot-years?${params.toString()}`,
  );
}

/** One security's daily hot-stock tech profile — the mean + median
 *  over the day's rolling hot set of the eight technical metrics (each
 *  also as its own-history percentile), from
 *  analysis.market_crowdedness_hot_tech. Rolling only — no hot_year. */
export function fetchMarketCrowdednessHotTech(
  code: string,
  secType: MarketCrowdednessSecType,
): Promise<MarketCrowdednessHotTechResponse> {
  const params = new URLSearchParams();
  params.set("code", code);
  params.set("sec_type", secType);
  return fetchJson<MarketCrowdednessHotTechResponse>(
    `/api/analysis/market-crowdedness/hot-tech?${params.toString()}`,
  );
}

/** The small-cap rotation study series (analysis.smallcap_rotation) —
 *  the 中小盘 theme composite vs BOTH its comparators (2026-12-17 study:
 *  user-directed "should study small cap vs large cap, and small cap vs
 *  broadmarket index" — the large-cap 沪深300 AND the broad-market 上证
 *  指数) beside the large-cap crowd gauge, with the crowd x shock
 *  comparison. The page's 中小盘 mode panel data. `industry` (optional)
 *  names the pair's picked broadmarket leg — a 宽基/BROAD classification
 *  id whose equal-weight member-return composite rides back as leg_ret
 *  (the SEED family BROAD_SSE sends NO override — its flagship 000001
 *  上证指数 IS the stored comparator). `subjectCode` / `benchmarkCode`
 *  (optional digit index codes) override the subject / broadmarket leg
 *  with one index's own daily returns — the nav's L3 index pick renders
 *  the corresponding index. */
export function fetchMarketCrowdednessSmallCap(
  industry?: string,
  subjectCode?: string,
  benchmarkCode?: string,
): Promise<SmallCapRotationResponse> {
  const params = new URLSearchParams();
  if (industry) params.set("industry", industry);
  if (subjectCode) params.set("subject_code", subjectCode);
  if (benchmarkCode) params.set("benchmark_code", benchmarkCode);
  const qs = params.toString();
  return fetchJson<SmallCapRotationResponse>(
    `/api/analysis/market-crowdedness/small-cap${qs ? `?${qs}` : ""}`,
  );
}
