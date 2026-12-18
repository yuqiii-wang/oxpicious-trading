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
  /** A few keyword tags. */
  tags: string[];
}

export const DEBT_ANALYSES: DebtAnalysisCard[] = [
  {
    slug: "yield-curves",
    title: "ChinaBond Yield Curves (中债收益率曲线)",
    description:
      "One ChinaBond yield curve per debt type picked in the nav — its " +
      "yield to maturity and the credit / term spread at a standard tenor.",
    tags: ["中债", "yield curve", "spread"],
  },
  {
    slug: "equity-premium",
    title: "Equity-Bond Premium (股债性价比)",
    description:
      "An index's earnings yield minus the 10Y CGB yield inside its " +
      "rolling 3-year ±1σ/2σ channel — high means equities cheap vs " +
      "bonds.",
    tags: ["股债性价比", "earnings yield", "channel"],
  },
  {
    slug: "stock-bond-seesaw",
    title: "Stock-Bond See-Saw (股债跷跷板)",
    description:
      "The rolling same-day relation between an index's return and CGB " +
      "yield changes — correlation and beta across tenors and windows.",
    tags: ["股债跷跷板", "rolling corr", "beta"],
  },
  {
    slug: "curve-pca",
    title: "Treasury-Curve PCA (主成分)",
    description:
      "Level / slope / curvature principal components of the CGB curve's " +
      "daily changes (1Y–30Y), point-in-time.",
    tags: ["PCA", "level/slope/curvature", "CGB"],
  },
  {
    slug: "carry",
    title: "Carry & Roll-down (骑乘)",
    description:
      "Each CGB tenor's carry over the DR007 fixing, its one-year " +
      "roll-down, and the ride-the-curve sum.",
    tags: ["carry", "骑乘", "DR007"],
  },
  {
    slug: "ncd-policy-spread",
    title: "NCD vs Policy Rates (同业存单 vs 政策利率)",
    description:
      "The 1Y NCD yield curves (AAA / AA+ / AA) against the MLF and 7D " +
      "OMO policy-rate steps, with the six spreads.",
    tags: ["NCD", "MLF", "OMO", "spreads"],
  },
  {
    slug: "cn-us-spread",
    title: "CN–US Spread (中美利差)",
    description:
      "Matched CGB and US Treasury yields at 2Y–30Y and their spreads — " +
      "the foreign-flow / CNY-pressure gauge.",
    tags: ["中美利差", "CGB", "UST"],
  },
  {
    slug: "short-term-movements",
    title: "Short-Term Movements (短期高低位)",
    description:
      "Each ChinaBond series' short-term movement against its " +
      "trailing-year range — Roof/Floor trendlines, RSI state shading " +
      "and yield streaks.",
    tags: ["trendlines", "RSI", "streaks"],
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

/** The cumulative-column family of one tenor: ytd_corr_<tenor> (the
 *  calendar-year corr) and the 5y cap window's corr_<tenor>_1260 (the
 *  2026-12-15 lookback cap; was exp_corr_<tenor>, EXPANDING since the
 *  index's first row). */
export function seesawCumulativeColumn(
  kind: "ytd_corr" | "cap",
  tenor: DebtSeesawTenor,
): `corr_${DebtSeesawTenor}_1260` | `ytd_corr_${DebtSeesawTenor}` {
  return kind === "cap" ? `corr_${tenor}_1260` : `ytd_corr_${tenor}`;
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
