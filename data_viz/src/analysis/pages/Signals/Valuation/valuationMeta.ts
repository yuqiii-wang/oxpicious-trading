/**
 * The Valuation page's display vocabulary — the valuation TYPE labels
 * (the page's type pick), the valuation SUB TYPE words (the rules under a
 * type) and the curve formatters. Mirrors the signal-code-trend kit's
 * `families` registry: the rules panel, the chart and the history panel
 * consume THIS registry and never name a type themselves — a new type is
 * one label here (the label_dim mirror `valuation_type` /
 * `valuation_sub_type` stays the source of truth server-side; an unknown
 * code falls back to its raw literal).
 */
import {
  BOLL_BAND_COLOR,
  DIV_EST_COLOR,
  IV_BLUE,
  PE_COLOR,
  SPOT_COLOR,
} from "@/theme/chart-palette";
import type { ValuationPerformanceRow } from "@shared/types";
import type { ValuationSide } from "./ValuationSideChip";

/** The Signals Valuation API prefix — the cache invalidation target of
 *  the nav Refresh and of the page's ad-hoc run (every Signals Valuation
 *  read). */
export const VALUATION_API_PREFIX = "/api/analysis/signals/valuation/";

/** The VALUATION TYPE labels — the type picker's options (server order:
 *  pe, pe_ratio, equity_bond_premium, spread_treasury, spread_policy,
 *  bond_equity_premium — the rules response's first-seen order per
 *  security; the equity scopes carry pe + pe_ratio + the equity-bond
 *  premium, the debt scope the two spreads + the reverse premium). */
export const VALUATION_TYPE_LABELS: Record<string, string> = {
  pe: "PE",
  pe_ratio: "PE ratio",
  equity_bond_premium: "Equity-bond premium",
  spread_treasury: "Spread vs treasury",
  spread_policy: "Spread vs policy",
  bond_equity_premium: "Bond-equity premium",
};

/** The VALUATION SUB TYPE words — the rule under the picked type. */
export const VALUATION_SUB_TYPE_LABELS: Record<string, string> = {
  level: "level",
};

/** The VALUATION SIDES in display order (the static.label_dim
 *  'valuation_side' words the API decodes — cheap, then expensive). A
 *  side is a READING, never a trigger (valuation does not trigger
 *  buy/sell). */
export const VALUATION_SIDES: readonly ValuationSide[] = ["cheap", "expensive"];

/** The VALUATION TARGETS in display order (the static.label_dim
 *  'valuation_target' words the API decodes — curve, then underlying).
 *  The TARGET dim (2026-12-07, user-directed "add another dim for
 *  underlying curve"): curve = the rule's own valuation curve, underlying
 *  = the security's movement curve with no benchmark. */
export const VALUATION_TARGETS: readonly ValuationPerformanceRow["target"][] = [
  "curve",
  "underlying",
];

/** A target's display word. */
export const valuationTargetLabel = (target: string): string =>
  target === "underlying" ? "Underlying" : "Curve";

export function valuationTypeLabel(valuationType: string): string {
  return VALUATION_TYPE_LABELS[valuationType] ?? valuationType;
}

/** The `type · sub` display of one rule — the rules panel's first
 *  column (the signal tier's `family · sub` record name). */
export function valuationRuleName(
  valuationType: string,
  valuationSubType: string,
): string {
  const sub = VALUATION_SUB_TYPE_LABELS[valuationSubType] ?? valuationSubType;
  return `${valuationTypeLabel(valuationType)} · ${sub}`;
}

/** A rule's row key ("type|sub") — the rules table's expansion key. */
export const valuationRuleKey = (r: {
  valuation_type: string;
  valuation_sub_type: string;
}): string => `${r.valuation_type}|${r.valuation_sub_type}`;

/** A curve value in its own unit: a ratio (PE) at 2 decimals, signed
 *  basis points, a percentile. */
export function formatCurveValue(unit: string, value: number): string {
  if (unit === "bp") return `${value > 0 ? "+" : ""}${value.toFixed(1)} bp`;
  if (unit === "percentile") return `${(value * 100).toFixed(0)}%`;
  return value.toFixed(2);
}

/** One curve color per rule under a type (the legend / series order) —
 *  theme tokens only, so a type's several curves read as distinct
 *  series in either theme. */
const CURVE_COLORS: readonly string[] = [
  PE_COLOR,
  IV_BLUE,
  DIV_EST_COLOR,
  SPOT_COLOR,
  BOLL_BAND_COLOR,
];

export function curveColor(index: number): string {
  return CURVE_COLORS[index % CURVE_COLORS.length];
}

/** A forecast measure — a forward HIGH / LOW — in its unit: a signed
 *  percent (a % change of the curve's level vs the run's date — a PE
 *  curve) or signed basis points (a spread curve). 1 decimal. */
export function fmtMeasure(unit: ValuationPerformanceRow["unit"], v: number): string {
  const body = `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(1)}`;
  return unit === "bp" ? `${body} bp` : `${body}%`;
}

/** The unit word of a forecast measure's unit ("% chg" of the curve's
 *  level / "bp") — the measure is always the curve's change vs its level
 *  at the run's date. */
export const measureUnitWord = (unit: ValuationPerformanceRow["unit"]): string =>
  unit === "bp" ? "bp" : "% chg";

/** A signed number at 1 decimal, no unit — the compact "high/low" pair
 *  of the rules panel's evidence cell (the unit is stated once). */
export function fmtMeasurePlain(v: number): string {
  return `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(1)}`;
}

/** A run row's forward-window state: `complete` — the horizon's rows
 *  have all elapsed and the forecast is realized; `live` — only part of
 *  the horizon exists and the forecast is the extremes SO FAR; `empty` —
 *  fewer than one month of rows follows the date (the run states
 *  nothing), or no usable value follows on the target. */
export type RunWindowState = "complete" | "live" | "empty";

export const runWindowState = (r: ValuationPerformanceRow): RunWindowState =>
  r.fwd_high == null
    ? "empty"
    : r.fwd_rows < r.horizon_rows
      ? "live"
      : "complete";

/** The one-month minimum in rows — the rows that must follow a run's
 *  date before its forecast is stated (`min_rows` off the row's own
 *  provenance — the rule document's definition; 21 = 252 / 12 when the
 *  provenance does not carry it). */
export const runMinRows = (r: ValuationPerformanceRow): number => {
  const v = r.rule_params?.min_rows;
  return typeof v === "number" && Number.isFinite(v) && v > 0 ? v : 21;
};

/** The horizons of a rule's run rows in their served order (the
 *  static.label_dim 'valuation_horizon' code order: 1y, 2y, 3y, 5y). */
export function snapshotHorizons(rows: readonly ValuationPerformanceRow[]): string[] {
  const seen: string[] = [];
  for (const r of rows) {
    if (!seen.includes(r.horizon)) seen.push(r.horizon);
  }
  return seen;
}

/** The run dates of a history response in their served order — the
 *  MONTH ENDS of the curve, newest first (the performance view orders by
 *  date DESC). The first is the latest date's run. */
export function snapshotDates(rows: readonly ValuationPerformanceRow[]): string[] {
  const seen: string[] = [];
  for (const r of rows) {
    if (!seen.includes(r.date)) seen.push(r.date);
  }
  return seen;
}

/** The valuation sub types of a history response in their served order. */
export function snapshotSubTypes(rows: readonly ValuationPerformanceRow[]): string[] {
  const seen: string[] = [];
  for (const r of rows) {
    if (!seen.includes(r.valuation_sub_type)) seen.push(r.valuation_sub_type);
  }
  return seen;
}

/** The newest run date of a rule's rows (null = not evaluated). */
export function snapshotAsOf(rows: readonly ValuationPerformanceRow[]): string | null {
  return rows.reduce<string | null>(
    (acc, r) => (acc == null || r.date > acc ? r.date : acc),
    null,
  );
}
