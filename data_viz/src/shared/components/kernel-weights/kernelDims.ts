/**
 * kernelDims — the CONTINUOUS kernels' DIM registry, the display mirror.
 *
 * EVERY DIM IS A RULE (2026-12-14, user-directed "refactor CONTINUOUS
 * KERNELS to that every dim is mapped to a rule, e.g., pe as a dim, pe
 * ratio another dim"; it was one valuation, one risk and one position
 * kernel). The three continuous kernels are three FAMILIES — the rule
 * kinds — and each dim of their series is one rule with its own weight:
 *
 *   VALUATION  one dim per valuation curve (the curve's own-history
 *              percentile rank → cheapness; a PE reads high = dear, a
 *              spread or a premium reads high = cheap),
 *   RISK       one dim per risk curve (its rank → risk; the curve's high
 *              end is its risk reading),
 *   POSITION   the strategy's own held position (the one dim of its
 *              family — no source curve).
 *
 * A dim belongs to the security types its pipeline publishes it for
 * (`secTypes`: the margin balance left the equity scopes on 2026-12-12
 * and rides industry + exchange; debt publishes no risk curve) and has
 * data or not on a study's frames — the trainer probes, the registry
 * only says which exist.
 *
 * This module READS and LABELS stored dims; it is never a source of
 * config values. The Python truth it mirrors:
 * strategy/factors_and_algos/_kernel/sources.py (CONTINUOUS_DIMS —
 * the same order, the registry order the tilts accumulate in) and
 * _kernel/config.py (_legacy_continuous — a v8–v10 kernel block's
 * valuation / risk / position blocks projected onto the dim its codes
 * named).
 */
import type { StrategySecType } from "@shared/types";

/** The three continuous kernels — the RULE KINDS a dim rides under. */
export type ContinuousKernelName = "valuation" | "risk" | "position";

export const CONTINUOUS_KERNEL_ORDER: readonly ContinuousKernelName[] = [
  "valuation",
  "risk",
  "position",
];

/** The equity scopes the valuation and the roof/floor curves publish for. */
const EQUITY: readonly StrategySecType[] = ["index", "etf", "stock"];
const ALL: readonly StrategySecType[] = ["index", "etf", "stock", "debt"];

const CHEAP_FAVOURS =
  "cheap favours holding — a bigger BUY, a smaller SELL; dear the other way";
const WIDE_FAVOURS =
  "a wide spread / fat premium = cheap: favours holding — a bigger BUY, a smaller SELL; tight / thin the other way";
const RISK_END =
  "the curve's high end (its risk reading) tilts away from holding — a smaller BUY, a bigger SELL; its low end the other way";

/** One dim of the registry: what it reads, how it scales a fired decision
 *  and where it publishes. */
export interface ContinuousDimMeta {
  /** The registry name — the payload's `continuous[].name`
   *  (Python ContinuousDimSpec.name). */
  readonly name: string;
  readonly family: ContinuousKernelName;
  /** The dim's short face (unique inside a scope). */
  readonly short: string;
  /** The dense daily series it reads at today. */
  readonly reads: string;
  /** How the reading scales a fired decision — a positive tilt favours
   *  holding: a bigger BUY, a smaller SELL. */
  readonly direction: string;
  readonly secTypes: readonly StrategySecType[];
}

function dim(
  name: string,
  short: string,
  reads: string,
  direction: string,
  secTypes: readonly StrategySecType[],
): ContinuousDimMeta {
  const family = name.split(".")[0] as ContinuousKernelName;
  return { name, family, short, reads, direction, secTypes };
}

const DAY_RANGES: readonly number[] = [60, 120, 252, 504];

/** THE REGISTRY — Python `sources.CONTINUOUS_DIMS` in its order: the
 *  valuation curves by their type code, the risk curves by (risk type,
 *  risk sub type), the position last. */
export const CONTINUOUS_DIMS: readonly ContinuousDimMeta[] = [
  dim("valuation.pe", "pe",
    "the PE's own-history percentile rank (cheap … dear)", CHEAP_FAVOURS, EQUITY),
  dim("valuation.spread_treasury", "spread_treasury",
    "the yield's spread to the CGB curve, own-history rank", WIDE_FAVOURS, ["debt"]),
  dim("valuation.spread_policy", "spread_policy",
    "the yield's spread to the OMO policy rate, own-history rank", WIDE_FAVOURS, ["debt"]),
  dim("valuation.pe_ratio", "pe_ratio",
    "the PE vs the SSE Composite's PE, own-history rank (cheap … dear)", CHEAP_FAVOURS, EQUITY),
  dim("valuation.equity_bond_premium", "equity_bond_premium",
    "the equity-bond premium 股债性价比 (100/PE − the 10Y CGB yield), own-history rank",
    WIDE_FAVOURS, EQUITY),
  dim("valuation.bond_equity_premium", "bond_equity_premium",
    "the reverse premium 债股性价比 (the yield − the SSE Composite's earnings yield), own-history rank",
    WIDE_FAVOURS, ["debt"]),
  // The margin balance rides industry + exchange only — no strategy
  // scope carries it; listed so the registry is whole.
  dim("risk.margin.balance", "margin",
    "the margin financing balance 融资余额 (EMA6), own-history rank", RISK_END, []),
  // The FIRST market-wide dim (2026-12-17): the mean of the two
  // exchanges' margin financing balances — ONE series (stored at the
  // exchange scope's 'MEAN' code) every equity code reads by date; a
  // HIGH rank is the market's leveraged end.
  dim("risk.margin.exchange_mean", "margin_mean",
    "the market-wide mean of the two exchanges' margin balances 融资余额 (SS+SZ, EMA6), own-history rank", RISK_END, EQUITY),
  ...DAY_RANGES.map((d): ContinuousDimMeta => dim(
    `risk.roof_floor_gap.slope_${d}d`, `slope_${d}d`,
    `the pace off the active extreme of the ${d}-session roof/floor range, own-history rank`,
    RISK_END, EQUITY)),
  ...DAY_RANGES.map((d): ContinuousDimMeta => dim(
    `risk.roof_floor_gap.range_position_${d}d`, `range_${d}d`,
    `the close's position inside its ${d}-session roof/floor close range, own-history rank`,
    RISK_END, EQUITY)),
  // The trend dim (2026-12-16): the current rise/fall leg's monotonicity
  // — its top-20% zone measured era-stable on the underlying but
  // era-UNSTABLE as a fired-event scaler, so it ships at weight 0 (a
  // trainer coordinate, never a default).
  dim("risk.trend.leg_monotone", "leg_monotone",
    "the current trend leg's monotonicity (Kaufman efficiency 0..1, from the leg's 3rd day), own-history rank — the top-20% zone is a long, strongly monotone (trend-extended) leg",
    RISK_END, ["index", "etf", "stock"]),
  // The position dim reads its LIGHT side only (2026-12-15): the book
  // the strategy would hold with this dim inert, against its rolling
  // 252-bar peak — a book at or above the middle of its range adds
  // nothing (it was two-sided until then: a light book favoured holding).
  dim("position", "position",
    "the strategy's own held lots against their rolling 252-bar peak (empty … full)",
    "a light book tilts away from holding — a smaller BUY, a bigger SELL; a book at or above the middle of its range adds nothing",
    ALL),
];

const BY_NAME: ReadonlyMap<string, ContinuousDimMeta> = new Map(
  CONTINUOUS_DIMS.map((m) => [m.name, m] as const),
);
const BY_INDEX: ReadonlyMap<string, number> = new Map(
  CONTINUOUS_DIMS.map((m, i) => [m.name, i] as const),
);

/** A dim's registry entry — undefined for a name the registry does not
 *  know (it reads inert in Python; the UI shows the raw name). */
export function dimMeta(name: string): ContinuousDimMeta | undefined {
  return BY_NAME.get(name);
}

/** A dim's short face — a registered dim's own, else the raw name. */
export function dimShort(name: string): string {
  return BY_NAME.get(name)?.short ?? name;
}

/** The column-header faces of the dims whose short face is too long for a
 *  weight column (the header's info-mark carries the full name). */
const COL_LABEL: Readonly<Record<string, string>> = {
  equity_bond_premium: "eq_bond_prem",
  bond_equity_premium: "bd_eq_prem",
  spread_treasury: "spr_treasury",
  spread_policy: "spr_policy",
};

/** A dim's weight-column label — compact enough for a table header. */
export function dimColLabel(name: string): string {
  const short = dimShort(name);
  return COL_LABEL[short] ?? short;
}

/** A dim's family by its registry entry, else by its name's first part
 *  (a name the registry does not know), else undefined. */
export function dimFamily(name: string): ContinuousKernelName | undefined {
  const known = BY_NAME.get(name)?.family;
  if (known) return known;
  const head = name.split(".")[0] ?? "";
  return (CONTINUOUS_KERNEL_ORDER as readonly string[]).includes(head)
    ? (head as ContinuousKernelName)
    : undefined;
}

/** Every dim `secType`'s pipelines publish, in registry order. */
export function dimsForSecType(secType: string): readonly ContinuousDimMeta[] {
  return CONTINUOUS_DIMS.filter((m) => m.secTypes.includes(secType as StrategySecType));
}

/** Dim names in registry order (an unregistered name sorts last). */
export function sortDimNames<T extends { name: string }>(dims: readonly T[]): T[] {
  return [...dims].sort(
    (a, b) => (BY_INDEX.get(a.name) ?? CONTINUOUS_DIMS.length)
      - (BY_INDEX.get(b.name) ?? CONTINUOUS_DIMS.length),
  );
}

// ---------------------------------------------------------------------------
//  A v8–v10 kernel's blocks → the dims their codes named
// ---------------------------------------------------------------------------

/** A block's curve codes — Python `config._legacy_code`: a non-negative
 *  integer, else unset. */
function codeOf(block: Record<string, unknown>, key: string): number | null {
  const v = block[key];
  return typeof v === "number" && Number.isInteger(v) && v >= 0 ? v : null;
}

function labelOf(labels: Readonly<Record<number, string>>, code: number | null, fallback: string): string {
  return code === null ? fallback : (labels[code] ?? fallback);
}

/** static.label_dim 'valuation_type' codes (the api's label-codes mirror). */
const VALUATION_TYPE_LABEL: Readonly<Record<number, string>> = {
  0: "pe",
  1: "spread_treasury",
  2: "spread_policy",
  3: "pe_ratio",
  4: "equity_bond_premium",
  5: "bond_equity_premium",
};
/** static.label_dim 'risk_type' codes. */
const RISK_TYPE_LABEL: Readonly<Record<number, string>> = {
  0: "margin",
  1: "roof_floor_gap",
};
/** static.label_dim 'risk_sub_type' codes. */
const RISK_SUB_TYPE_LABEL: Readonly<Record<number, string>> = {
  0: "balance",
  2: "slope_60d",
  3: "slope_120d",
  4: "slope_252d",
  5: "slope_504d",
  6: "range_position_60d",
  7: "range_position_120d",
  8: "range_position_252d",
  9: "range_position_504d",
};

/** A v8–v10 kernel's `valuation` / `risk` / `position` blocks PROJECTED
 *  onto the dims their codes named — exactly what Python
 *  `config._legacy_continuous` does: an unset code takes the scope's
 *  default (the raw PE on the equity scopes, the policy-rate spread on
 *  debt; the trailing-year roof/floor range position for risk). Returns
 *  the dims in registry order plus the position block's window. */
export function projectLegacyDims(
  kernel: Record<string, unknown>,
  secType?: string,
): { dims: { name: string; weight: number }[]; positionWindow: number } {
  const dims: { name: string; weight: number }[] = [];
  let positionWindow = 252;
  const block = (key: string): Record<string, unknown> | null =>
    isBlock(kernel[key]) ? (kernel[key] as Record<string, unknown>) : null;
  const weightOf = (b: Record<string, unknown>): number =>
    typeof b.weight === "number" && Number.isFinite(b.weight) && b.weight >= 0 ? b.weight : 0;

  const valuation = block("valuation");
  if (valuation) {
    const fallback = secType === "debt" ? "spread_policy" : "pe";
    dims.push({
      name: `valuation.${labelOf(VALUATION_TYPE_LABEL, codeOf(valuation, "valuation_type"), fallback)}`,
      weight: weightOf(valuation),
    });
  }
  const risk = block("risk");
  if (risk) {
    const type = labelOf(RISK_TYPE_LABEL, codeOf(risk, "risk_type"), "roof_floor_gap");
    const sub = labelOf(RISK_SUB_TYPE_LABEL, codeOf(risk, "risk_sub_type"), "range_position_252d");
    dims.push({ name: `risk.${type}.${sub}`, weight: weightOf(risk) });
  }
  const position = block("position");
  if (position) {
    dims.push({ name: "position", weight: weightOf(position) });
    const w = codeOf(position, "window");
    if (w !== null && w >= 2) positionWindow = w;
  }
  return { dims: sortDimNames(dims), positionWindow };
}

function isBlock(v: unknown): boolean {
  return typeof v === "object" && v !== null && !Array.isArray(v) && typeof (v as { weight?: unknown }).weight === "number";
}
