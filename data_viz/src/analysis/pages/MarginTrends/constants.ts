/**
 * Shared constants for the Margin Trends analysis page sub-modules.
 */

/** Attribution toggle (user-directed 2026-12-12 "for risk and margin data,
 *  only show industry and exchange scope"): Industry (the industry's OWN
 *  SUM(stock+etf) margin curve from analysis.margin_industry_stats — ONE
 *  series, code = industry_id) or Exchange (the exchange's OFFICIAL
 *  market-wide totals from analysis.exchange_margin_summary — ONE series,
 *  code = 'SS'/'SZ'). The former index / etf attributions are no longer
 *  offered by this page (the API still serves them). */
export type MarginAttribution = "industry" | "exchange";
export const ATTRIBUTION_OPTIONS: MarginAttribution[] = [
  "industry",
  "exchange",
];

/** Series toggle: balance (融资余额) or buy (融资买入额). */
export type MarginSeries = "balance" | "buy";
export const SERIES_OPTIONS: MarginSeries[] = ["balance", "buy"];

/** Margin category (user-directed 2026-12-12 "on UI on two diff category
 *  ETF vs Stock to show margin"): which member side the industry curve
 *  plots. all = the combined SUM(stock+etf) curve
 *  (analysis.margin_industry_stats, the default), etf = the ETF side
 *  alone (margin_industry_stats' etf_* columns — ETFs mapped via their
 *  tracked index's industry), stock = the COMPOSITION-UNION stock side
 *  (analysis.margin_industry_stock_composition — the
 *  stats.industry_basic_stats member-index composition pattern, built by
 *  analysis.margins.industry_stocks). The overlays (Roof/Floor + EMA6)
 *  stay tied to the combined curve (all) — their sql views are computed
 *  on it only. */
export type MarginCategory = "all" | "etf" | "stock";

/** Chart-title label of a category. */
export const CATEGORY_LABELS: Record<MarginCategory, string> = {
  all: "All (SUM stock+ETF)",
  etf: "ETF members",
  stock: "Stock (member-index compositions)",
};

/** Value-mode toggle (industry attribution only — the only one backed by
 *  analysis.margin_industry_stats): raw = the SUM(stock+etf) member-total
 *  curve; normalized = the SUM of the per-side member AVERAGES over
 *  non-null non-zero members (*_norm cols) — the per-member-normalized
 *  curve, comparable across industries with different member counts.
 *  The amplification analytics (returns / vol / buy-share terciles) stay
 *  raw-based in both modes. */
export type MarginValueMode = "raw" | "normalized";
export const VALUE_MODE_OPTIONS: MarginValueMode[] = ["raw", "normalized"];

/** Roof/Floor-Gaps window picks (trading rows) — the ma-spread Roof/Floor
 *  Gaps row's six lookbacks. The gap overlay (the displayed member-average
 *  curve minus the trailing window's rolling MIN/MAX of itself, the
 *  ma-spread read-time gap logic served by the industry_series_gaps sql
 *  view) applies ONLY in normalized mode, with member-delta change dates
 *  excluded server-side from every window and NULLed on the day. */
export const GAP_WINDOWS = [60, 120, 252, 504, 756, 1260] as const;
export type GapWindow = (typeof GAP_WINDOWS)[number];
/** Default gap pick when the Normalized toggle goes on — 120 trading
 *  rows (~half a year), the middle short lookback. */
export const GAP_DEFAULT_WINDOW: GapWindow = 120;

/** Chip label of a gap window — the sub-year windows in trading days,
 *  the multi-year ones in years (the ma-spread roofFloorWindowLabel's
 *  convention, re-declared page-locally). */
export function gapWindowLabel(w: number): string {
  if (w === 504) return "2y";
  if (w === 756) return "3y";
  if (w === 1260) return "5y";
  return `${w}d`;
}

/** Which Roof/Floor row owns the shared window slot (the ma-spread
 *  RoofFloor section's model): "trend" renders the window's rolling
 *  MAX/MIN LINES over the curve, "gaps" the band-offset gap plot. The
 *  EMA6 button is the third overlay of the same exclusive group. */
export type RfMode = "trend" | "gaps";
