/**
 * The Risks page's display vocabulary — the risk TYPE labels (the page's
 * type pick), the risk SUB TYPE words (the rules under a type) and the
 * curve formatters. Mirrors Signals/Valuation/valuationMeta.ts.
 */
import {
  BOLL_BAND_COLOR,
  DIV_EST_COLOR,
  IV_BLUE,
  PE_COLOR,
  SPOT_COLOR,
} from "@/theme/chart-palette";
import type { RiskPerformanceRow } from "@shared/types";
import type { RiskSide } from "./RiskSideChip";

/** The Signals Risks API prefix — cache invalidation target of nav
 *  Refresh and of the page's ad-hoc run. */
export const RISKS_API_PREFIX = "/api/analysis/signals/risks/";

/** The RISK TYPE labels — margin (the industry scope's per-member-
 *  normalized balance curve) and roof_floor_gap (2026-12-12, the
 *  MA-Spread Roof/Floor Gaps family — the etf / index / stock scopes;
 *  its sub types: the range-position day ranges and, the same day, the
 *  slope day ranges — both split to one rule per window, mapping 1:1,
 *  2026-12-13). */
export const RISK_TYPE_LABELS: Record<string, string> = {
  margin: "Margin",
  roof_floor_gap: "Roof/Floor Gaps",
};

/** The RISK SUB TYPE words — the rule under the picked type (the curve
 *  grain IS the rule grain: each sub type its own curve + rank). The
 *  roof/floor gap family ships ONE RULE PER DAY RANGE in both its
 *  sub-type families (2026-12-13, user-directed "for Roof/Floor Gaps ·
 *  range position, also split to 60d, 120d, 252d and 504d to map
 *  Roof/Floor Gaps · slope" — the single-window `range_position` /
 *  `slope` words retired with the splits), the two families' windows
 *  mapping 1:1. */
export const RISK_SUB_TYPE_LABELS: Record<string, string> = {
  balance: "balance",
  range_position_60d: "range position 60d",
  range_position_120d: "range position 120d",
  range_position_252d: "range position 252d",
  range_position_504d: "range position 504d",
  slope_60d: "slope 60d",
  slope_120d: "slope 120d",
  slope_252d: "slope 252d",
  slope_504d: "slope 504d",
};

/** The RISK SIDES in display order (high, then low) — the generic
 *  positional pair (user-directed 2026-12-11 "the side is only named
 *  high/low"); the rule's reading says what each end means. */
export const RISK_SIDES: readonly RiskSide[] = ["high", "low"];

/** The rule-READING word a side carries for the picked rule — which end
 *  of the rank the document anchors (the margin balance: the HIGH end is
 *  the leveraged side). The side's NAME is high/low; this is what the
 *  rule's reading calls it. A rule whose reading carries its OWN
 *  ``side_words`` (the roof/floor gap rule: roof-pressed / floor-tested)
 *  renders those instead of the leveraged/deleveraged pair. */
export const riskReadingWord = (
  side: RiskSide,
  leveragedEnd: "low" | "high" | null | undefined,
): string =>
  leveragedEnd == null
    ? side
    : side === leveragedEnd ? "leveraged" : "deleveraged";

export const riskSideWord = (
  side: RiskSide,
  reading: { leveraged_end?: "low" | "high"; side_words?: Record<string, string> | null } | null
    | undefined,
): string => {
  const own = reading?.side_words?.[side];
  if (own) return own;
  return riskReadingWord(side, reading?.leveraged_end);
};

/** The RISK TARGETS in display order (curve, then underlying). */
export const RISK_TARGETS: readonly RiskPerformanceRow["target"][] = [
  "curve",
  "underlying",
];

export const riskTargetLabel = (target: string): string =>
  target === "underlying" ? "Underlying" : "Curve";

export function riskTypeLabel(riskType: string): string {
  return RISK_TYPE_LABELS[riskType] ?? riskType;
}

export function riskRuleName(riskType: string, riskSubType: string): string {
  const sub = RISK_SUB_TYPE_LABELS[riskSubType] ?? riskSubType;
  return `${riskTypeLabel(riskType)} · ${sub}`;
}

export const riskRuleKey = (r: {
  risk_type: string;
  risk_sub_type: string;
}): string => `${r.risk_type}|${r.risk_sub_type}`;

/** A curve value in its own unit: yuan formatted in 亿 (or 万 below 1亿
 *  — the house Amt convention), ratio at 2 decimals, signed bp,
 *  percentile, or a percent level (the roof/floor range position). */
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

export function fmtMeasure(
  unit: RiskPerformanceRow["unit"],
  v: number,
): string {
  const body = `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(1)}`;
  if (unit === "bp") return `${body} bp`;
  if (unit === "pp") return `${body} pt`;
  return `${body}%`;
}

/** The unit word the rules panel's evidence caption names — a % change,
 *  a basis-point change, or a percentage-point move of the curve. */
export const measureUnitWord = (unit: RiskPerformanceRow["unit"]): string =>
  unit === "bp" ? "bp" : unit === "pp" ? "% pt" : "% chg";

export function fmtMeasurePlain(v: number): string {
  return `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(1)}`;
}

export type RunWindowState = "complete" | "live" | "empty";

export const runWindowState = (r: RiskPerformanceRow): RunWindowState =>
  r.fwd_high == null
    ? "empty"
    : r.fwd_rows < r.horizon_rows
      ? "live"
      : "complete";

export const runMinRows = (r: RiskPerformanceRow): number => {
  const v = r.rule_params?.min_rows;
  return typeof v === "number" && Number.isFinite(v) && v > 0 ? v : 21;
};

export function snapshotHorizons(rows: readonly RiskPerformanceRow[]): string[] {
  const seen: string[] = [];
  for (const r of rows) {
    if (!seen.includes(r.horizon)) seen.push(r.horizon);
  }
  return seen;
}

export function snapshotDates(rows: readonly RiskPerformanceRow[]): string[] {
  const seen: string[] = [];
  for (const r of rows) {
    if (!seen.includes(r.date)) seen.push(r.date);
  }
  return seen;
}

export function snapshotSubTypes(rows: readonly RiskPerformanceRow[]): string[] {
  const seen: string[] = [];
  for (const r of rows) {
    if (!seen.includes(r.risk_sub_type)) seen.push(r.risk_sub_type);
  }
  return seen;
}

export function snapshotAsOf(rows: readonly RiskPerformanceRow[]): string | null {
  return rows.reduce<string | null>(
    (acc, r) => (acc == null || r.date > acc ? r.date : acc),
    null,
  );
}
