/**
 * Shared constants for the Analysis "Debt" page sub-modules
 * (the analysis.debt_* tables behind /analysis/debt).
 */
import type { DebtCarryRow, DebtSeesawTenor, DebtStockBondSeesawRow } from "@shared/types";

/** The page's endpoint prefix — page refresh invalidates the whole prefix. */
export const DEBT_ANALYTICS_API_PREFIX = "/api/analysis/debt/";

/** The landing page's cards — one dedicated page per analysis
 *  (/analysis/debt/<slug>), in panel order. */
export interface DebtAnalysisCard {
  slug: string;
  title: string;
  description: string;
}

export const DEBT_ANALYSES: DebtAnalysisCard[] = [
  {
    slug: "yield-curves",
    title: "ChinaBond Yield Curves (中债收益率曲线)",
    description:
      "One ChinaBond yield curve by debt type — 利率债 (the treasury " +
      "curve) / 信用债 (中短期票据 · 城投债 · 二级资本债 · 同业存单, by " +
      "rating) — picked in the classification nav: its yield to maturity " +
      "and its spread (credit vs CGB, or term vs 1Y) at a standard tenor.",
  },
  {
    slug: "equity-premium",
    title: "Equity-Bond Premium (股债性价比)",
    description:
      "An index's earnings yield (100/PE) minus the 10Y CGB yield — the " +
      "sell-side 股债收益差 — inside its rolling 3-year ±1σ/2σ channel, " +
      "with the two legs (earnings yield, 10Y CGB) on a right axis. High " +
      "= equities cheap vs bonds. Built nightly for every index; the " +
      "classification nav is scoped to the flagship benchmark indices " +
      "(宽基基准) — other indices are disabled.",
  },
  {
    slug: "stock-bond-seesaw",
    title: "Stock-Bond See-Saw (股债跷跷板)",
    description:
      "Does an index see-saw against China treasury yields? The same-day " +
      "relation between the index's return and the CGB yield change — " +
      "rolling correlation / beta at 1Y / 5Y / 10Y / 30Y over 20 / 60 / 120 " +
      "sessions, the calendar-year and the since-2020 correlation. " +
      "Positive = the classic see-saw (stocks up → yields up → bonds " +
      "down); negative = stocks and bonds rallying together. Built nightly " +
      "for every index. The classification nav is scoped to the flagship " +
      "benchmark indices (宽基基准) — other indices are disabled.",
  },
  {
    slug: "curve-pca",
    title: "Treasury-Curve PCA (主成分)",
    description:
      "Level / slope / curvature principal components of the CGB curve's " +
      "daily changes (1Y–30Y), point-in-time loadings: cumulative scores " +
      "in bp, each factor's variance share, and the loadings per tenor. " +
      "The classification nav (debt mode) is scoped to the treasury curve.",
  },
  {
    slug: "carry",
    title: "Carry & Roll-down (骑乘)",
    description:
      "Each CGB tenor's carry over the DR007 fixing (FDR007), its " +
      "one-year roll-down on the day's curve, and the ride-the-curve sum " +
      "— the expected annual return over funding under an unchanged curve. " +
      "The classification nav (debt mode) is scoped to the treasury curve.",
  },
  {
    slug: "ncd-policy-spread",
    title: "NCD vs Policy Rates (同业存单 vs 政策利率)",
    description:
      "The 1Y NCD yield curves (AAA / AA+ / AA) against the MLF and 7D " +
      "OMO policy-rate steps, and the six spreads — the bank term-funding " +
      "liquidity gauge. The MLF leg ends 2025-04-28 (multiple-price MLF). " +
      "The classification nav (debt mode) picks the rating curve in focus.",
  },
  {
    slug: "cn-us-spread",
    title: "CN–US Spread (中美利差)",
    description:
      "The matched CGB and US Treasury yields at 2Y / 5Y / 10Y / 30Y and " +
      "the CGB−UST spreads — the foreign-flow / CNY-pressure gauge. " +
      "Negative = the CGB yields less than the UST (standing since 2022). " +
      "The classification nav (debt mode) is scoped to the treasury curve " +
      "— the spread's China leg.",
  },
  {
    slug: "yield-streaks",
    title: "Yield Streaks (band-break)",
    description:
      "The PE card's Valuation Streaks pattern on the yield level: each " +
      "ChinaBond series (treasury 1Y–30Y + the 12 credit curves) is tested " +
      "against its own month-anchored trailing percentile band — a HIGH " +
      "streak = the yield stretched vs its own history, a LOW streak = " +
      "compressed (yields historically high or low). Picked in the " +
      "classification nav (debt mode) by curve family → rating curve; the " +
      "tenor rides the card.",
  },
  {
    slug: "short-term-movements",
    title: "Short-Term Movements (短期高低位)",
    description:
      "Each ChinaBond series' short-term movement against its own " +
      "trailing-year range: the Roof/Floor Trendlines card draws the " +
      "structural roof/floor anchor lines per window with the " +
      "quantitative est levels per method, and the RSI State overlay " +
      "shades the short-term signal rule's recent-high sessions per " +
      "RSI window (rsi30 / rsi25 — the yield stretched high = the " +
      "bond at its year-low price = buy). Picked in the classification " +
      "nav (debt mode) by curve family → rating curve; the tenor rides " +
      "the card.",
  },
];

/** The carry panel's three readings (the metric toggle). */
export const CARRY_METRICS = [
  { id: "carry", label: "Carry", note: "yield − DR007 fixing" },
  { id: "rolldown", label: "Roll-down", note: "one-year ageing gain on today's curve" },
  { id: "excess_return", label: "Carry + roll", note: "the ride-the-curve payoff under an unchanged curve" },
] as const;

export type CarryMetric = (typeof CARRY_METRICS)[number]["id"];

/** Percentage points → bp (the panel's reading unit); null stays null. */
export function toBp(v: number | null): number | null {
  return v == null ? null : v * 100;
}

/** Two-decimal number format for tooltips (null / NaN → "—"). */
export function fmtNum2(v: unknown): string {
  const n = Number(v);
  return v == null || !Number.isFinite(n) ? "—" : n.toFixed(2);
}

/** The carry table's numeric columns (every key but the date). */
export type CarryColumn = Exclude<keyof DebtCarryRow, "date">;

/** The carry column of one metric at one tenor (the table's naming). */
export function carryColumn(metric: CarryMetric, tenor: string): CarryColumn {
  return `${metric}_${tenor}` as CarryColumn;
}

// ---- Stock-bond see-saw (股债跷跷板) ---------------------------------------

/** The rolling chart's two readings (the metric toggle). */
export const SEESAW_METRICS = [
  { id: "corr", label: "Corr", note: "Pearson corr of the index return and the CGB yield change" },
  { id: "beta", label: "Beta", note: "bp of CGB yield change per 1% of index return (the OLS slope)" },
] as const;

export type SeesawMetric = (typeof SEESAW_METRICS)[number]["id"];

/** The rolling windows, in sessions (60 = the study's headline window). */
export const SEESAW_WINDOWS = [20, 60, 120] as const;

export type SeesawWindow = (typeof SEESAW_WINDOWS)[number];

/** The rolling column of one metric at one tenor over one window
 *  (the table's naming: corr_10y_60, beta_30y_120, …). */
export function seesawColumn(
  metric: SeesawMetric,
  tenor: DebtSeesawTenor,
  window: SeesawWindow,
): keyof DebtStockBondSeesawRow & `${SeesawMetric}_${string}` {
  return `${metric}_${tenor}_${window}`;
}

/** The cumulative column of one tenor: ytd_corr_<tenor> / exp_corr_<tenor>. */
export function seesawCumulativeColumn(
  kind: "ytd_corr" | "exp_corr",
  tenor: DebtSeesawTenor,
): keyof DebtStockBondSeesawRow & `${typeof kind}_${string}` {
  return `${kind}_${tenor}`;
}

/** The CGB yield level column of one tenor (cb_1y … cb_30y). */
export function seesawYieldColumn(
  tenor: DebtSeesawTenor,
): keyof DebtStockBondSeesawRow & `cb_${string}` {
  return `cb_${tenor}`;
}

/** A signed 3-decimal correlation for tooltips / captions ("+0.206",
 *  "−0.125"; null / NaN → "—"). */
export function fmtCorr(v: unknown): string {
  const n = Number(v);
  return v == null || !Number.isFinite(n) ? "—" : (n >= 0 ? "+" : "−") + Math.abs(n).toFixed(3);
}
