/**
 * Analysis "Debt" tab (analysis.debt_analytics → the analysis.debt_*
 * tables). The endpoints behind /analysis/debt. All rely on the LRU TTL
 * cache only (no version check — the analysis schema is recomputed by
 * the Python pipeline); page refresh invalidates the whole
 * "/api/analysis/debt/" prefix.
 */
import { fetchJson } from "./_cache";
import type {
  DebtCarryResponse,
  DebtCnUsSpreadResponse,
  DebtCurvePcaLoadingsResponse,
  DebtCurvePcaResponse,
  DebtCurveSeriesResponse,
  DebtCurveTenorsResponse,
  DebtBroadMarketFlagshipsResponse,
  DebtEquityPremiumCodesResponse,
  DebtEquityPremiumResponse,
  DebtNcdPolicySpreadResponse,
  DebtRoofFloorRegistryResponse,
  DebtRoofFloorResponse,
  DebtStockBondSeesawResponse,
  DebtYieldStreaksResponse,
  SectorNode,
} from "@shared/types";

/** The classification nav's debt-mode tree: the ChinaBond yield curves'
 *  debt-type classification — L1 risk class (利率债 / 信用债) → L2 curve
 *  family → the curve as the item (code = the curve key). The one tree
 *  every debt-mode nav plugs in (DEBT_NAV_SOURCE). */
export function fetchDebtThemes(): Promise<SectorNode[]> {
  return fetchJson<SectorNode[]>("/api/analysis/debt/themes");
}

/** The broad-market FLAGSHIP indices (the benchmark_broadmarket tag, 宽基基准)
 *  — the classification-nav scope of the debt-EQUITY pages (Equity-Bond
 *  Premium, Stock-Bond See-Saw): only these index items are enabled there.
 *  Under the debt prefix, so the page Refresh drops it with the trees. */
export function fetchDebtBroadMarketFlagships(): Promise<DebtBroadMarketFlagshipsResponse> {
  return fetchJson<DebtBroadMarketFlagshipsResponse>(
    "/api/analysis/debt/themes/broad-market-flagships",
  );
}

/** The standard tenors ONE ChinaBond curve publishes (bond_tenor labels,
 *  ascending maturity) — the tenor toggle of its yield chart. */
export function fetchDebtCurveTenors(code: string): Promise<DebtCurveTenorsResponse> {
  const params = new URLSearchParams({ code });
  return fetchJson<DebtCurveTenorsResponse>(
    `/api/analysis/debt/yield-curve/tenors?${params.toString()}`,
  );
}

/** ONE curve's full yield + spread series at one tenor, read through the
 *  classification's link to the curve's rows (the UI slices via
 *  dataZoom). spread_kind says whether the spread is a credit or a term
 *  spread. The query string IS the cache key, so each curve/tenor pick
 *  keeps its own TTL entry. */
export function fetchDebtCurveSeries(
  code: string,
  tenor: string,
): Promise<DebtCurveSeriesResponse> {
  const params = new URLSearchParams({ code, tenor });
  return fetchJson<DebtCurveSeriesResponse>(
    `/api/analysis/debt/yield-curve?${params.toString()}`,
  );
}

/** The indices that currently HAVE equity-premium rows (the 10 study
 *  indices nightly, plus whatever was built on demand) with their display
 *  names. The Equity-Bond Premium page navigates by the classification
 *  tree instead; this is the built-rows registry. */
export function fetchDebtEquityPremiumCodes(): Promise<DebtEquityPremiumCodesResponse> {
  return fetchJson<DebtEquityPremiumCodesResponse>(
    "/api/analysis/debt/equity-premium/codes",
  );
}

/** One index's FULL daily equity-bond premium series (the UI slices via
 *  dataZoom): earnings yield, the 10Y CGB yield, the premium, its
 *  rolling 756-row mean / std and z-score, and the expanding percentile —
 *  plus the two frontiers the page's on-demand build button keys on:
 *  last_date (the series' last row) and source_last_date (the latest
 *  date the index's PE source could build; null = no usable index PE).
 *  The query string IS the cache key, so each index toggle keeps its
 *  own TTL entry. */
export function fetchDebtEquityPremium(code: string): Promise<DebtEquityPremiumResponse> {
  const params = new URLSearchParams();
  params.set("code", code);
  return fetchJson<DebtEquityPremiumResponse>(
    `/api/analysis/debt/equity-premium?${params.toString()}`,
  );
}

/** One index's FULL daily stock-bond see-saw series (股债跷跷板; the UI
 *  slices via dataZoom): the index close and the 1Y / 5Y / 10Y / 30Y CGB
 *  yields, the index return and each tenor's yield change, the rolling
 *  correlation / beta per tenor per window (20 / 60 / 120), the expanding
 *  and the year-to-date correlation — plus the two frontiers the page's
 *  on-demand build button keys on: last_date (the series' last row) and
 *  source_last_date (the latest date the index's close source could
 *  build; null = no usable index close). The query string IS the cache
 *  key, so each index toggle keeps its own TTL entry. */
export function fetchDebtStockBondSeesaw(code: string): Promise<DebtStockBondSeesawResponse> {
  const params = new URLSearchParams();
  params.set("code", code);
  return fetchJson<DebtStockBondSeesawResponse>(
    `/api/analysis/debt/stock-bond-seesaw?${params.toString()}`,
  );
}

/** The treasury curve's level / slope / curvature PCA factor scores
 *  (cumulative pp since 2020-01-02) + variance shares per trading day. */
export function fetchDebtCurvePca(): Promise<DebtCurvePcaResponse> {
  return fetchJson<DebtCurvePcaResponse>("/api/analysis/debt/curve-pca");
}

/** The PCA factor loadings per tenor on ONE date (the latest row on or
 *  before `asOf`, today when omitted). */
export function fetchDebtCurvePcaLoadings(
  asOf?: string,
): Promise<DebtCurvePcaLoadingsResponse> {
  const params = new URLSearchParams();
  if (asOf) params.set("date", asOf);
  const qs = params.toString();
  return fetchJson<DebtCurvePcaLoadingsResponse>(
    `/api/analysis/debt/curve-pca/loadings${qs ? `?${qs}` : ""}`,
  );
}

/** The CGB tenor carry & roll-down panel: the DR007 fixing funding rate,
 *  each tenor's carry, one-year roll-down and their sum (pp per year). */
export function fetchDebtCarry(): Promise<DebtCarryResponse> {
  return fetchJson<DebtCarryResponse>("/api/analysis/debt/carry");
}

/** The 1Y NCD yields by rating against the MLF / 7D OMO policy-rate
 *  steps and their spreads. */
export function fetchDebtNcdPolicySpread(): Promise<DebtNcdPolicySpreadResponse> {
  return fetchJson<DebtNcdPolicySpreadResponse>(
    "/api/analysis/debt/ncd-policy-spread",
  );
}

/** The matched CGB / US Treasury yields (2Y/5Y/10Y/30Y) and the CGB−UST
 *  spreads (中美利差) — rows only on dates both curves are published. */
export function fetchDebtCnUsSpread(): Promise<DebtCnUsSpreadResponse> {
  return fetchJson<DebtCnUsSpreadResponse>("/api/analysis/debt/cn-us-spread");
}

/** Every ChinaBond yield series' band-break excursion streaks (treasury +
 *  credit curves): the episodes where the yield stayed above (side "high")
 *  or below ("low") its own trailing percentile band, per window /
 *  tightness combo — the whole registry; the page filters client-side. */
export function fetchDebtYieldStreaks(): Promise<DebtYieldStreaksResponse> {
  return fetchJson<DebtYieldStreaksResponse>("/api/analysis/debt/yield-streaks");
}

/** The roof/floor REGISTRY — every (curve, tenor) series the roof/floor
 *  stack builds (the yield-streaks registry) with names: the Short-Term
 *  Movements page's nav scope + tenor chips, and the Short-Term Tech
 *  curve panel's tenor row. */
export function fetchDebtRoofFloorRegistry(): Promise<DebtRoofFloorRegistryResponse> {
  return fetchJson<DebtRoofFloorRegistryResponse>(
    "/api/analysis/debt/roof-floor/registry",
  );
}

/** The picked curve × tenor series' roof/floor trendlines panels (the
 *  Short-Term Movements page's card AND the Short-Term Tech curve
 *  signal panel — one fetch for both): the anchor lines per window
 *  carrying the short-term signal rule columns, + the est levels per
 *  method × window — index-aligned rows off the lines table's own
 *  dates. The query string IS the cache key, so each series pick keeps
 *  its own TTL entry. */
export function fetchDebtRoofFloor(
  code: string,
  tenor: string,
): Promise<DebtRoofFloorResponse> {
  const params = new URLSearchParams({ code, tenor });
  return fetchJson<DebtRoofFloorResponse>(
    `/api/analysis/debt/roof-floor?${params.toString()}`,
  );
}
