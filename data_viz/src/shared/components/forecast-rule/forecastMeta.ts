/**
 * The SHARED display helpers of the forecast-rule pages (2026-12-14,
 * user-directed "refactor and simplify analysis signals risks to
 * reference valuation rules") — the formatters and snapshot reducers
 * that used to live as verbatim twins in Signals/Valuation/
 * valuationMeta.ts and Signals/Risks/risksMeta.ts. Family VOCABULARY
 * (the type / sub-type label registries, the side words, the API
 * prefixes) stays in each family's config; everything structural is
 * here.
 */
import {
  BOLL_BAND_COLOR,
  DIV_EST_COLOR,
  IV_BLUE,
  PE_COLOR,
  SPOT_COLOR,
} from "@/theme/chart-palette";

/** A forecast measure — a forward HIGH / LOW — in its unit: signed
 *  percent (a % change of the curve's level vs the run's date), signed
 *  basis points (a spread curve), or signed percentage points (a
 *  bounded positional gauge). 1 decimal. */
export function fmtMeasure(unit: string, v: number): string {
  const body = `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(1)}`;
  if (unit === "bp") return `${body} bp`;
  if (unit === "pp") return `${body} pt`;
  return `${body}%`;
}

/** The unit word a caption names — a % change, a basis-point change,
 *  or a percentage-point move of the curve. */
export const measureUnitWord = (unit: string): string =>
  unit === "bp" ? "bp" : unit === "pp" ? "% pt" : "% chg";

/** A signed number at 1 decimal, no unit — the compact "high/low" pair
 *  of the rules panel's evidence cell (the unit is stated once). */
export function fmtMeasurePlain(v: number): string {
  return `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(1)}`;
}

/** A curve value in its own unit: yuan in 亿 (or 万 below 1亿 — the
 *  house Amt convention), ratio at 2 decimals, signed bp, percentile,
 *  or a percent level (the roof/floor range position). */
export function formatCurveValue(unit: string, value: number): string {
  if (unit === "yuan") {
    const abs = Math.abs(value);
    if (abs >= 1e8) return `${(value / 1e8).toFixed(2)}亿`;
    if (abs >= 1e4) return `${(value / 1e4).toFixed(1)}万`;
    return `${value.toFixed(0)}元`;
  }
  if (unit === "bp") return `${value > 0 ? "+" : ""}${value.toFixed(1)} bp`;
  if (unit === "percentile") return `${(value * 100).toFixed(0)}%`;
  if (unit === "percent") return `${value.toFixed(1)}%`;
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

/** A target's display word (the TARGET dim: the rule's own curve vs
 *  the security's underlying movement curve). */
export const forecastTargetLabel = (target: string): string =>
  target === "underlying" ? "Underlying" : "Curve";

/** The `type · sub` display of one rule — the rules panel's first
 *  column (the signal tier's `family · sub` record name). */
export function forecastRuleName(
  typeLabels: Record<string, string>,
  subTypeLabels: Record<string, string>,
  type: string,
  subType: string,
): string {
  const typeWord = typeLabels[type] ?? type;
  const sub = subTypeLabels[subType] ?? subType;
  return `${typeWord} · ${sub}`;
}

/** A rule's row key ("type|sub") — the rules table's expansion key. */
export const forecastRuleKey = (r: {
  type: string;
  sub_type: string;
}): string => `${r.type}|${r.sub_type}`;

/** A run row's forward-window state: `complete` — the horizon's rows
 *  have all elapsed and the forecast is realized; `live` — only part of
 *  the horizon exists and the forecast is the extremes SO FAR; `empty` —
 *  fewer than one month of rows follows the date (the run states
 *  nothing), or no usable value follows on the target. */
export type RunWindowState = "complete" | "live" | "empty";

export const runWindowState = (r: {
  fwd_high: number | null;
  fwd_rows: number;
  horizon_rows: number;
}): RunWindowState =>
  r.fwd_high == null
    ? "empty"
    : r.fwd_rows < r.horizon_rows
      ? "live"
      : "complete";

/** The one-month minimum in rows — the rows that must follow a run's
 *  date before its forecast is stated (`min_rows` off the row's own
 *  provenance — the rule document's definition; 21 = 252 / 12 when the
 *  provenance does not carry it). */
export const runMinRows = (r: {
  rule_params?: Record<string, unknown>;
}): number => {
  const v = r.rule_params?.min_rows;
  return typeof v === "number" && Number.isFinite(v) && v > 0 ? v : 21;
};

/** The horizons of a rule's run rows in their served order (the
 *  static.label_dim horizon code order: 1y, 2y, 3y, 5y). */
export function snapshotHorizons(rows: readonly { horizon: string }[]): string[] {
  const seen: string[] = [];
  for (const r of rows) {
    if (!seen.includes(r.horizon)) seen.push(r.horizon);
  }
  return seen;
}

/** The run dates of a history response in their served order — the
 *  MONTH ENDS of the curve, newest first (the performance view orders by
 *  date DESC). The first is the latest date's run. */
export function snapshotDates(rows: readonly { date: string }[]): string[] {
  const seen: string[] = [];
  for (const r of rows) {
    if (!seen.includes(r.date)) seen.push(r.date);
  }
  return seen;
}

/** The sub types of a run-row slice in their served order. */
export function snapshotSubTypes(rows: readonly { sub_type: string }[]): string[] {
  const seen: string[] = [];
  for (const r of rows) {
    if (!seen.includes(r.sub_type)) seen.push(r.sub_type);
  }
  return seen;
}

/** The newest run date of a rule's rows (null = not evaluated). */
export function snapshotAsOf(
  rows: readonly { date: string }[],
): string | null {
  return rows.reduce<string | null>(
    (acc, r) => (acc == null || r.date > acc ? r.date : acc),
    null,
  );
}
