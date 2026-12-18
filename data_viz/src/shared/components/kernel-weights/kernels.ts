/**
 * kernels — the display side of the strategy's ONE trained param: the
 * CONVOLUTION KERNELS (2026-12-12, user-directed — the pairwise weight
 * matrix is removed; reshaped 2026-12-14).
 *
 * Two KINDS of kernel read two kinds of input (2026-12-14, user-directed
 * "only custom and short term movs signals have actions, the valuation,
 * risk and position three kernels are designed to process continuous
 * data"):
 *
 * EVENT KERNELS — over the signals' sparse events; the only ACTION sources.
 *   - GATE kernel — a weight per family (the custom rules + the
 *     Short-Term Movs families), applied at t: gate = Σ g_f·sig_f[t] / Σ g_f.
 *     The gate ALONE decides whether a decision fires (|gate| ≥ the dust
 *     threshold 5 — 2026-12-14 gate control). A signal's weight moves in
 *     the NINE steps 0 / 0.25 / 0.5 / 0.75 / 1 / 1.25 / 1.5 / 1.75 / 2
 *     (2026-12-14, user-directed "should apply on custom and short term
 *     mov signals"; it was 0 / 0.5 / 1 / 2).
 *   - HISTORY kernel — THE HISTORY DESCRIPTOR TENSOR (2026-12-15,
 *     user-directed "the history potential design … is too naive, need
 *     add dim such as signal count, total confidence, etc, and let extend
 *     to 10d history"; it was the 5 × 2 day-potential matrix): one cell
 *     per (lag day t-1..t-10, descriptor, side). A lag day carries five
 *     per-side READINGS over the accumulated families' signals on that
 *     bar — did the side fire (`any`), the signal count (`count`), the
 *     total confidence (`total` — the former day potential), the fired
 *     signals' average confidence (`mean`) and the strongest single
 *     signal (`max`); the custom rules are never accumulated (a day-0
 *     trigger). Each cell's weight says how hard that reading counts.
 *     The history may carry a value on any bar but never acts alone:
 *     when the gate fires and the history AGREES with its side,
 *     conf = clip(gate + amplify·hist, ±100); when it DISAGREES, the
 *     gate nullifies the history and fires alone.
 *   - The AMPLIFICATION factor.
 *
 * CONTINUOUS KERNELS — over dense daily series (2026-12-13, user-directed
 * "only Today"; every dim a rule since 2026-12-14, user-directed "every
 * dim is mapped to a rule, e.g., pe as a dim, pe ratio another dim").
 * VALUATION / RISK / POSITION are the three rule KINDS; each dim of
 * their series — every valuation curve, every risk curve, the position —
 * is its own rule with its own weight, read at today into a signed TILT
 * (positive = favours holding — a bigger BUY, a smaller SELL): a BUY is
 * scaled by (1 + tilt), a SELL by (1 − tilt), clamped to [threshold, 100]
 * on the gate's side. They never fire an action, never cancel one, never
 * flip a side and never enter a day's potentials. A dim is inert at
 * weight 0 (the default). The registry of dims: kernelDims.ts.
 *
 * A day's weight and a continuous dim's weight move in 0 / 0.5 / 1 / 2;
 * the amplification in 0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2. The NEUTRAL
 * kernel — the naive gate (every family 1.0), history off, every
 * continuous dim inert — is the plain equal-weight blend: the production
 * default and what an untrained portfolio runs.
 *
 * This module READS and LABELS stored kernels; it is never a source of
 * config values. The Python truth it mirrors:
 *   kernel shape + the neutral constructor + gate_weights_of +
 *     history_cells + the legacy projections:
 *     strategy/factors_and_algos/_kernel/config.py (KernelParams)
 *   the lag days and the descriptor registry:
 *     strategy/factors_and_algos/_kernel/data_definitions.py
 *   the dim registry + a v8–v10 block's projection onto dims:
 *     strategy/factors_and_algos/_kernel/sources.py (kernelDims.ts here)
 *   the blend (gate / day readings / history / amplify / nullify / the
 *     continuous dims' tilt):
 *     strategy/factors_and_algos/_kernel/pipeline.py + continuous.py
 *   the hierarchical staged trainer (gate → history → scaling — the
 *     amplification grid + the continuous dims' sweeps since 2026-12-14)
 *     + the test gate:
 *     strategy/factors_and_algos/_kernel/train/
 */
import {
  DEFAULT_HISTORY_DESCRIPTOR,
  HISTORY_DESCRIPTOR_NAMES,
  KERNEL_WEIGHT_LEVELS,
  SEARCHED_HISTORY_DESCRIPTOR_NAMES,
  SIGNAL_WEIGHT_LEVELS,
  type HistoryDescriptorName,
  type KernelPayload,
  type TrainConfigRow,
  type TrainRunRow,
  type TrainStageBlock,
  type TrainTrialRow,
} from "@/lib/api-client";
import { fmtDate } from "@/shared/datetime";
import {
  CONTINUOUS_KERNEL_ORDER,
  dimFamily,
  dimShort,
  dimsForSecType,
  projectLegacyDims,
  sortDimNames,
  type ContinuousKernelName,
} from "./kernelDims";

export type { ContinuousKernelName };

export function isParamsRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

// ---------------------------------------------------------------------------
//  Readers
// ---------------------------------------------------------------------------

/** The signal families a strategy name selects — "portfolio:a+b+c" →
 *  [a, b, c]; a bare family name → itself; oracle → none. The optional
 *  _ft{N} run-identity suffix is ignored. */
export function familiesOfStrategyName(strategyName: string): string[] {
  const base = strategyName.replace(/_ft\d+$/, "");
  if (base.startsWith("portfolio:")) {
    return base
      .slice("portfolio:".length)
      .split("+")
      .map((s) => s.trim())
      .filter(Boolean);
  }
  return base && base !== "oracle" ? [base] : [];
}

/** One cell of the history tensor as the readers see it (Python
 *  config.HistoryDayCfg): a lag day's reading pair under one DESCRIPTOR
 *  and its two weights. `buy` scales the BUY reading at t − lag, `sell`
 *  the SELL reading; both 0 = the cell is out of the history. `desc` is
 *  the descriptor's registry name (a row stored without one reads
 *  `total`; a name the registry does not list rides under its own
 *  column). */
export interface HistoryDayView {
  lag: number;
  desc: string;
  buy: number;
  sell: number;
  /** Set on a LEGACY row (recorded before 2026-12-14 — a weight per
   *  (lag, family)): the stored family weights it was PROJECTED from,
   *  buy = sell = their mean (Python config._legacy_day) on the `total`
   *  reading. */
  legacy?: Readonly<Record<string, number>>;
}

/** One continuous DIM as the readers see it (Python
 *  config.ContinuousDimCfg): the registry name and the dim's weight
 *  (0 = inert). */
export interface ContinuousDimView {
  name: string;
  weight: number;
}

/** The kernel as the readers see it: the stored payload with every
 *  history row in cell form (its descriptor named) and the continuous
 *  dims as one list — a v8–v10 payload's valuation / risk / position
 *  blocks projected onto the dims their codes named. */
export type KernelView = Omit<
  KernelPayload,
  "history" | "continuous" | "valuation" | "risk" | "position"
> & {
  history: readonly HistoryDayView[];
  /** Every continuous dim the kernel LISTS, inert or live, in registry
   *  order (a trained v11 payload lists every dim its study probed; a
   *  projected v8–v10 payload its three blocks; the neutral kernel
   *  none). */
  dims: readonly ContinuousDimView[];
  /** The position dim's rolling reference window in bars. */
  positionWindow: number;
};

function finiteMap(raw: unknown): Record<string, number> {
  const out: Record<string, number> = {};
  if (isParamsRecord(raw)) {
    for (const [f, w] of Object.entries(raw)) {
      if (typeof w === "number" && Number.isFinite(w)) out[f] = w;
    }
  }
  return out;
}

function finiteOr0(v: unknown): number {
  return typeof v === "number" && Number.isFinite(v) ? v : 0;
}

/** A stored history row's descriptor — its `desc` when it is a string,
 *  else `total` (every row recorded before v12 reads the total
 *  confidence). A name the registry does not list stays as written: the
 *  readers show it under its own column rather than mislabelling it. */
function descriptorOf(item: Record<string, unknown>): string {
  return typeof item.desc === "string" && item.desc ? item.desc : DEFAULT_HISTORY_DESCRIPTOR;
}

/** Narrow a stored payload to a kernel; null for anything else (a missing
 *  block, a legacy weight-matrix payload). A history row recorded before
 *  2026-12-14 (`{lag, weights: {family: w}}`) projects onto the tensor's
 *  `total` cells exactly as the blend reads it — buy = sell = the mean
 *  family weight (Python config.legacy_day_mean) — and keeps its family
 *  weights on `legacy`, so the UI can say the row is a projection. A
 *  cell row names its descriptor (v12); without one it reads `total`.
 *  The continuous dims are the v11 `continuous` list, or — a payload
 *  recorded before it — the valuation / risk / position blocks projected
 *  onto the dims their codes named (Python config._legacy_continuous;
 *  `secType` picks the scope's default curve where a block names none). */
export function parseKernel(v: unknown, secType?: string): KernelView | null {
  if (!isParamsRecord(v) || !isParamsRecord(v.gate)) return null;
  const gate = finiteMap(v.gate);
  const history: HistoryDayView[] = [];
  if (Array.isArray(v.history)) {
    for (const item of v.history) {
      if (!isParamsRecord(item) || typeof item.lag !== "number" || !Number.isFinite(item.lag)) {
        continue;
      }
      if (isParamsRecord(item.weights) && !("buy" in item)) {
        const legacy = finiteMap(item.weights);
        const values = Object.values(legacy);
        const mean = values.length > 0
          ? values.reduce((a, w) => a + w, 0) / values.length
          : 0;
        history.push({ lag: item.lag, desc: DEFAULT_HISTORY_DESCRIPTOR, buy: mean, sell: mean, legacy });
      } else if (typeof item.buy === "number" || typeof item.sell === "number") {
        history.push({
          lag: item.lag,
          desc: descriptorOf(item),
          buy: finiteOr0(item.buy),
          sell: finiteOr0(item.sell),
        });
      }
    }
  }
  const amplify = typeof v.amplify === "number" && Number.isFinite(v.amplify)
    ? v.amplify
    : 1.0;
  let dims: ContinuousDimView[] = [];
  let positionWindow = 252;
  if (Array.isArray(v.continuous)) {
    for (const row of v.continuous) {
      if (!isParamsRecord(row) || typeof row.name !== "string" || !row.name) continue;
      if (dims.some((d) => d.name === row.name)) continue;
      dims.push({ name: row.name, weight: finiteOr0(row.weight) });
    }
  } else {
    const projected = projectLegacyDims(v, secType);
    dims = projected.dims;
    positionWindow = projected.positionWindow;
  }
  if (typeof v.position_window === "number" && Number.isFinite(v.position_window) && v.position_window >= 2) {
    positionWindow = v.position_window;
  }
  return { gate, history, amplify, dims: sortDimNames(dims), positionWindow };
}

const isOn = (w: number): boolean => Math.abs(w) > 1e-9;

/** Every gate weight is 1.0, no history cell carries weight and no
 *  continuous dim is live — the neutral kernel (the plain equal-weight
 *  blend). A live continuous dim scales the confidence, so it is a
 *  trained kernel even on a naive gate with the history off. */
export function isNeutralKernel(kernel: KernelView | null): boolean {
  if (kernel == null) return true;
  const gws = Object.values(kernel.gate);
  const gateNaive =
    gws.length === 0 || gws.every((w) => Math.abs(w - 1) < 1e-9);
  const histOff = kernel.history.every((d) => !isOn(d.buy) && !isOn(d.sell));
  return gateNaive && histOff && !hasContinuousKernels(kernel);
}

// ---------------------------------------------------------------------------
//  The gate kernel — by kernel and dimension
// ---------------------------------------------------------------------------

/** One GATE DIM as the readers see it (Python `_kernel.gate_dims.GateDim`):
 *  the gate map's key, its kind, the family that bears it and its kernel
 *  weight (0 = the map does not name it — out of the gate). */
export interface GateDimView {
  key: string;
  kind: "family" | "custom_rule" | "compounding";
  /** The bearer family (a rule dim: "custom"; a co-fire dim: the family
   *  whose co-fire signal it is; a family dim: itself). */
  family: string;
  label: string;
  weight: number;
}

/** The POSITIVE custom rules' PER-SIDE gate dims — the individual custom
 *  rules signals the gate's `custom:<sub>:<side>` dims carry (Python
 *  `_kernel.gate_dims.CUSTOM_RULE_SUB_TYPES` × `DIM_SIDES`; the netted
 *  `custom:<sub_type>` dim is retired since 2026-12-17 — a stored map
 *  key resolves nowhere). The tier's NO-ACTION rules ride the
 *  `no_action` block's admission flags, never a gate dim. */
export const CUSTOM_RULE_DIMS: readonly { key: string; label: string }[] = [
  { key: "custom:6600:buy", label: "open_close_gap buy" },
  { key: "custom:6600:sell", label: "open_close_gap sell" },
  { key: "custom:6601:buy", label: "ema6_slope_gap buy" },
  { key: "custom:6601:sell", label: "ema6_slope_gap sell" },
  { key: "custom:6603:buy", label: "ema6_slope_deacceleration buy" },
  { key: "custom:6603:sell", label: "ema6_slope_deacceleration sell" },
];

/** The ADMITTED no-action rules — the `no_action` block's per-rule
 *  admission flags (Python `_kernel.gate_dims.ADMITTED_RULE_SUB_TYPES`,
 *  from the custom tier's config; 6604 no_jump is structurally outside
 *  the marks view). Absent flag = on. */
export const NO_ACTION_RULES: readonly { sub: number; name: string }[] = [
  { sub: 6605, name: "no_capitulation_sell" },
  { sub: 6606, name: "no_breakout_sell" },
  { sub: 6607, name: "no_climax_buy" },
  { sub: 6608, name: "no_lone_jump_buy" },
  { sub: 6609, name: "no_panic_sell" },
  { sub: 6610, name: "no_conflict_buy" },
  { sub: 6611, name: "no_conflict_sell" },
];

/** The selection families that carry NO family dim of their own — they
 *  join the gate only through their individual RULE dims (Python
 *  `_kernel.data_definitions.RULE_DIM_FAMILIES`; custom since the
 *  user-directed "remove custom (netted)", 2026-12-15 — a stored gate
 *  map key `custom` is ignored by the blend and rendered nowhere). */
export const RULE_DIM_FAMILIES: readonly string[] = ["custom"];

/** True when a selection family carries its own family dim in the gate
 *  (Python `_kernel.gate_dims.is_gate_family`). */
export const isGateFamily = (name: string): boolean => !RULE_DIM_FAMILIES.includes(name);

/** The gate dims a selection carries — the mirror of Python
 *  `available_gate_dims`: the FAMILY dims (the selection's order, a
 *  rules-only family left out), then the dim keys the selection can
 *  carry sorted by key (the co-fire dims `compounding:<family>`, then
 *  the individual custom rules), each with the kernel's weight (an
 *  EMPTY gate map = the naive gate over the family dims — every dim key
 *  0). */
export function gateDimsOf(
  kernel: KernelView | null,
  families: readonly string[],
): GateDimView[] {
  const named = kernel != null && Object.keys(kernel.gate).length > 0;
  const weightOf = (key: string, isFamily: boolean): number => {
    if (!named) return isFamily ? 1 : 0;   // the naive gate over the family dims
    const w = kernel?.gate[key];
    return typeof w === "number" && Number.isFinite(w) ? w : 0;
  };
  const dims: GateDimView[] = families.filter(isGateFamily).map((f) => ({
    key: f,
    kind: "family",
    family: f,
    label: f,
    weight: weightOf(f, true),
  }));
  const extras: GateDimView[] = [];
  const accumulated = families.filter((f) => f !== "custom");
  for (const f of accumulated) {
    extras.push({
      key: `compounding:${f}`,
      kind: "compounding",
      family: f,
      label: `${f} co-fire`,
      weight: weightOf(`compounding:${f}`, false),
    });
  }
  if (families.includes("custom")) {
    for (const rule of CUSTOM_RULE_DIMS) {
      extras.push({
        key: rule.key,
        kind: "custom_rule",
        family: "custom",
        label: rule.label,
        weight: weightOf(rule.key, false),
      });
    }
  }
  return [...dims, ...extras.sort((a, b) => a.key.localeCompare(b.key))];
}

/** A gate dim's KERNEL GROUP — the gate table's rows ride under (the
 *  display order the Model Configs dialog renders: custom (its
 *  individual rules), short term movs (the families), compounding (the
 *  co-fire signals); the amplification its own group). */
export function gateDimGroup(d: GateDimView): "custom" | "short term movs" | "compounding" {
  if (d.kind === "custom_rule") return "custom";
  if (d.kind === "compounding") return "compounding";
  return "short term movs";
}

/** The gate table's KERNEL GROUPS in display order (Python
 *  CONTINUOUS_KERNELS' mirror for the event side; the amplification is
 *  the fourth group's single row). */
export const GATE_KERNEL_ORDER: readonly string[] = [
  "custom",
  "short term movs",
  "compounding",
];

/** A gate DIM KEY's kernel group — the gate map's key (a family name, an
 *  individual custom rule, a co-fire dim) under the group its table row
 *  rides. */
export function gateDimGroupOfKey(name: string): string {
  if (name.startsWith("compounding:")) return "compounding";
  if (name.startsWith("custom:")) return "custom";
  return "short term movs";
}

/** A gate DIM KEY's chip label — the family itself; the individual
 *  rule's "open_close_gap (6600)"; the co-fire's "<family> co-fire". */
export function gateDimChipLabel(name: string): string {
  if (!name.includes(":")) return name;
  if (name.startsWith("compounding:")) {
    return `${name.slice("compounding:".length)} co-fire`;
  }
  return CUSTOM_RULE_DIMS.find((r) => r.key === name)?.label ?? name;
}

/** The history table's KERNELS — the descriptors' display names (Python
 *  HISTORY_DESCRIPTORS' `reads`; the three the trainer searches first).
 *  The lag days are the dims. */
export const HISTORY_KERNEL_LABELS: Readonly<Record<string, string>> = {
  any: "Any",
  count: "Count",
  total: "Total confidence",
  mean: "Mean confidence",
  max: "Single Max confidence",
};

export function historyKernelLabel(desc: string): string {
  return HISTORY_KERNEL_LABELS[desc] ?? desc;
}

// ---------------------------------------------------------------------------
//  The history kernel — the descriptor tensor
// ---------------------------------------------------------------------------

/** The tensor's lag days — its rows (Python
 *  _kernel.data_definitions.HISTORY_LAGS: t-1..t-10 since 2026-12-15;
 *  the day matrix read t-1..t-5). */
export const HISTORY_LAGS: readonly number[] = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10];

export type KernelSide = "buy" | "sell";

/** The tensor's two sides — a lag day's BUY reading and its SELL reading
 *  (Python POTENTIAL_SIDES). */
export const POTENTIAL_SIDES: readonly KernelSide[] = ["buy", "sell"];

/** One descriptor of the registry — what a lag day's per-side reading
 *  measures over the accumulated families' signals on that bar (Python
 *  _kernel.data_definitions.HISTORY_DESCRIPTORS). */
export interface HistoryDescriptorMeta {
  readonly name: HistoryDescriptorName;
  readonly reads: string;
}

/** The descriptor registry, in registry order (the order the blend's
 *  weights pack in). The TRAINER sweeps the SEARCHED three below; `any`
 *  and `mean` stay listed because a row trained before 2026-12-15's
 *  narrowing names them and reads as recorded. */
export const HISTORY_DESCRIPTORS: readonly HistoryDescriptorMeta[] = [
  { name: "any", reads: "the side fired that day (100) or not (0)" },
  {
    name: "count",
    reads: "signal count — the gate weight of the families that fired on the side, % of the gate total",
  },
  {
    name: "total",
    reads: "total confidence — the fired families' gate-weighted confidence, % of the gate total (the former day potential)",
  },
  { name: "mean", reads: "the fired signals' gate-weighted average confidence" },
  { name: "max", reads: "the strongest single fired signal's confidence" },
];

/** What a descriptor reads, by name; null for a name the registry does
 *  not list. */
export function descriptorReads(name: string): string | null {
  return HISTORY_DESCRIPTORS.find((d) => d.name === name)?.reads ?? null;
}

/** The descriptors the TRAINER sweeps — count / total / max since
 *  2026-12-15 (Python data_definitions.SEARCHED_HISTORY_DESCRIPTORS):
 *  Stage B's cells, and the columns a kernel table shows by default. */
export const SEARCHED_HISTORY_DESCRIPTORS: readonly string[] = SEARCHED_HISTORY_DESCRIPTOR_NAMES;

/** The SEARCHED tensor's size in cells — lag days × the searched
 *  descriptors × sides (what a Stage B sweeps now). */
export const SEARCHED_HISTORY_CELLS: number =
  HISTORY_LAGS.length * SEARCHED_HISTORY_DESCRIPTORS.length * POTENTIAL_SIDES.length;

/** The REGISTRY tensor's size in cells — lag days × every descriptor ×
 *  sides (what a Stage B recorded on 2026-12-15 before the narrowing
 *  swept). */
export const HISTORY_CELLS: number = HISTORY_LAGS.length * HISTORY_DESCRIPTORS.length * POTENTIAL_SIDES.length;

/** The descriptors a list of cells names: the registry's in registry
 *  order, then any name the registry does not list in first-seen order. */
export function descriptorsOf(cells: readonly HistoryDayView[]): readonly string[] {
  const out: string[] = [];
  for (const d of HISTORY_DESCRIPTOR_NAMES) {
    if (cells.some((c) => c.desc === d)) out.push(d);
  }
  for (const c of cells) {
    if (!out.includes(c.desc)) out.push(c.desc);
  }
  return out;
}

/** The cells the blend applies — Python KernelParams.history_cells():
 *  every row carrying at least one non-zero weight, by lag day then
 *  registry order (a descriptor the registry does not list rides last
 *  within its lag). Keyed `${lag}:${desc}`. */
export function historyCellsOf(kernel: KernelView | null): ReadonlyMap<string, HistoryDayView> {
  const out = new Map<string, HistoryDayView>();
  if (kernel == null) return out;
  const cells = kernel.history.filter((d) => isOn(d.buy) || isOn(d.sell));
  cells.sort((a, b) =>
    a.lag - b.lag
    || descriptorOrder(a.desc) - descriptorOrder(b.desc)
    || a.desc.localeCompare(b.desc));
  for (const cell of cells) out.set(historyCellKey(cell.lag, cell.desc), cell);
  return out;
}

/** A cell's map key — "lag:descriptor" (the trainer's coordinate stem,
 *  before the side). */
export function historyCellKey(lag: number, desc: string): string {
  return `${lag}:${desc}`;
}

/** The registry position of a descriptor name; a name the registry does
 *  not list sorts after every registered one. */
function descriptorOrder(desc: string): number {
  const idx = HISTORY_DESCRIPTOR_NAMES.indexOf(desc as HistoryDescriptorName);
  return idx < 0 ? HISTORY_DESCRIPTOR_NAMES.length : idx;
}

/** One cell's weight on one side — 0 when the cell is out of the history
 *  or the kernel carries none. */
export function historyWeightOf(
  kernel: KernelView | null,
  lag: number,
  desc: string,
  side: KernelSide,
): number {
  if (kernel == null) return 0;
  const cell = kernel.history.find((d) => d.lag === lag && d.desc === desc);
  if (!cell) return 0;
  return side === "buy" ? cell.buy : cell.sell;
}

/** A (lag day, descriptor, side) cell's key — "lag:desc:side" (the
 *  trainer's coordinate key, a cell's stem plus the side). */
export function historyCoordKey(lag: number, desc: string, side: KernelSide): string {
  return `${lag}:${desc}:${side}`;
}

/** One cell of the tensor, as the trainer names its coordinates. */
export interface HistoryCoord {
  lag: number;
  desc: string;
  side: KernelSide;
}

/** Split a coordinate key back into its cell (historyCoordKey's
 *  inverse); null for anything that is not one. */
export function parseHistoryCoordKey(key: string): HistoryCoord | null {
  const parts = key.split(":");
  if (parts.length !== 3) return null;
  const lag = Number(parts[0]);
  const side = parts[2];
  if (!Number.isInteger(lag) || (side !== "buy" && side !== "sell")) return null;
  return { lag, desc: parts[1], side };
}

/** Every (lag day, descriptor, side) weight the kernel carries — the
 *  mirror of Python KernelParams.history_cells() flattened per side:
 *  "lag:desc:side" → weight, over the cells that carry at least one. */
export function historyWeightsOf(kernel: KernelView | null): ReadonlyMap<string, number> {
  const out = new Map<string, number>();
  if (kernel == null) return out;
  for (const cell of kernel.history) {
    if (isOn(cell.buy)) out.set(historyCoordKey(cell.lag, cell.desc, "buy"), cell.buy);
    if (isOn(cell.sell)) out.set(historyCoordKey(cell.lag, cell.desc, "sell"), cell.sell);
  }
  return out;
}

/** True when the kernel is the trainer's NAIVE HISTORY — every lag day's
 *  total-confidence buy / sell reading at weight 1 and nothing else
 *  (Python KernelSpace.naive_full: the full-naive kernel's history, and
 *  Stage B's alternative seed). */
export function isNaiveHistory(kernel: KernelView | null): boolean {
  if (kernel == null || kernel.history.length === 0) return false;
  const cells = [...kernel.history].sort((a, b) => a.lag - b.lag);
  return cells.every((c, i) =>
    c.legacy === undefined
    && c.lag === i + 1
    && c.desc === DEFAULT_HISTORY_DESCRIPTOR
    && Math.abs(c.buy - 1) < 1e-9
    && Math.abs(c.sell - 1) < 1e-9);
}

/** One cell's compact face for a column — "total{b 1 · s 0.5}",
 *  "max{s 2}": its descriptor and the sides that carry weight. */
export function fmtCellCompact(cell: { desc: string; buy: number; sell: number }): string {
  const sides: string[] = [];
  if (isOn(cell.buy)) sides.push(`b ${fmtLevel(cell.buy)}`);
  if (isOn(cell.sell)) sides.push(`s ${fmtLevel(cell.sell)}`);
  return `${cell.desc}{${sides.join(" · ")}}`;
}

/** One lag day's face for a column — its live cells, registry order
 *  ("total{b 1 · s 0.5} max{s 2}"); "" when the day is out of the
 *  history. */
export function fmtLagDay(kernel: KernelView | null, lag: number): string {
  if (kernel == null) return "";
  const cells = kernel.history
    .filter((c) => c.lag === lag && (isOn(c.buy) || isOn(c.sell)))
    .sort((a, b) => descriptorOrder(a.desc) - descriptorOrder(b.desc) || a.desc.localeCompare(b.desc));
  return cells.map(fmtCellCompact).join(" ");
}

/** True when the kernel's history is on (any cell carries weight). */
export function hasHistory(kernel: KernelView | null): boolean {
  return kernel != null && kernel.history.some((d) => isOn(d.buy) || isOn(d.sell));
}

/** True when any history row is a projected legacy row — the kernel was
 *  trained before the day matrix and still stores a weight per (lag,
 *  family); retraining stores the tensor's cells. */
export function hasLegacyHistory(kernel: KernelView | null): boolean {
  return kernel != null && kernel.history.some((d) => d.legacy !== undefined);
}

/** A weight without trailing zeros — "1", "0.5", "0.75", "1.25" (the
 *  nine-step signal levels and the amplification grid carry quarter
 *  steps; toFixed(1) would round them off). */
export function fmtLevel(v: number): string {
  return String(Number(v.toFixed(2)));
}

/** One cell's face — "t-1{buy 1 · sell 0.5}" for the total-confidence
 *  descriptor (the trainer's own face, unchanged from the day matrix),
 *  "t-8:max{sell 2}" for another; the sides that carry no weight stay
 *  out. */
export function fmtHistoryCell(cell: { lag: number; desc: string; buy: number; sell: number }): string {
  const sides: string[] = [];
  if (isOn(cell.buy)) sides.push(`buy ${fmtLevel(cell.buy)}`);
  if (isOn(cell.sell)) sides.push(`sell ${fmtLevel(cell.sell)}`);
  const name = cell.desc === DEFAULT_HISTORY_DESCRIPTOR ? `t-${cell.lag}` : `t-${cell.lag}:${cell.desc}`;
  return `${name}{${sides.join(" · ")}}`;
}

/** The history kernel's one-line face — its live cells by lag day
 *  ("t-1{buy 1 · sell 0.5} t-2:max{sell 2}"); "" when the history is
 *  off. */
export function fmtHistory(kernel: KernelView | null): string {
  return [...historyCellsOf(kernel).values()].map(fmtHistoryCell).join(" ");
}

/** The per-DIM gate weights a blend applies — the mirror of Python
 *  `KernelParams.gate_dim_weights_of`: an empty gate map is the naive gate
 *  over the selection (every FAMILY dim 1.0); a family the gate does not
 *  name gets weight 0; the DIM KEYS the map names (the individual custom
 *  rules `custom:<sub_type>`, the co-fire dims `compounding:<family>`)
 *  ride beside the families at their stored weight. A rules-only family
 *  (custom — "remove custom (netted)") carries no family dim: it is not
 *  in the output and a stored `custom` key is ignored. */
export function gateWeightsOf(
  kernel: KernelView | null,
  families: readonly string[],
): Record<string, number> {
  const named = kernel != null && Object.keys(kernel.gate).length > 0;
  const out: Record<string, number> = {};
  for (const f of families) {
    if (!isGateFamily(f)) continue;
    const w = named ? kernel?.gate[f] : undefined;
    out[f] = typeof w === "number" && Number.isFinite(w) ? w : named ? 0 : 1;
  }
  if (named && kernel != null) {
    for (const [key, w] of Object.entries(kernel.gate)) {
      if (key.includes(":") && !(key in out)) {
        out[key] = typeof w === "number" && Number.isFinite(w) ? w : 0;
      }
    }
  }
  return out;
}

/** The families a gate map keeps in the blend (weight > 0); an EMPTY map
 *  is the naive gate — every family in. */
export function gateFamiliesOf(
  kernel: KernelView | null,
  families: readonly string[],
): readonly string[] {
  const weights = gateWeightsOf(kernel, families);
  return families.filter((f) => isOn(weights[f] ?? 0));
}

/** "macd 1 · mov_rsi 0.75" — a weight map's one-line face, families in
 *  the given order. */
export function fmtWeights(
  weights: Record<string, number>,
  families?: readonly string[],
): string {
  const names = families ?? Object.keys(weights);
  return names
    .filter((f) => weights[f] !== undefined)
    .map((f) => `${f} ${fmtLevel(weights[f] ?? 0)}`)
    .join(" · ");
}

// ---------------------------------------------------------------------------
//  The continuous kernels — every dim a rule
// ---------------------------------------------------------------------------

/** The three continuous kernels in their display order — the rule kinds
 *  the dims ride under (Python CONTINUOUS_KERNELS). */
export { CONTINUOUS_KERNEL_ORDER };

/** What a continuous kernel family does (the registry of its dims —
 *  what each reads and how it scales a fired decision — is
 *  kernelDims.ts). */
export interface ContinuousKernelMeta {
  /** The dense daily series its dims read at today. */
  readonly reads: string;
  /** How a dim's reading scales a fired decision — a positive tilt
   *  favours holding: a bigger BUY, a smaller SELL. */
  readonly direction: string;
}

export const CONTINUOUS_KERNEL_INFO: Readonly<Record<ContinuousKernelName, ContinuousKernelMeta>> = {
  valuation: {
    reads: "the valuation curves' own-history percentile ranks — one dim per curve (pe, pe ratio, the equity-bond premium; the spreads on debt)",
    direction: "cheap favours holding — a bigger BUY, a smaller SELL; dear the other way",
  },
  risk: {
    reads: "the risk curves' own-history percentile ranks — one dim per curve (the roof/floor slopes and range positions)",
    direction: "the curve's high end (its risk reading) tilts away from holding; its low end the other way",
  },
  position: {
    reads: "the strategy's own held lots against their rolling 252-bar peak (empty … full)",
    direction: "a light book tilts away from holding — a smaller BUY, a bigger SELL; a book at or above the middle of its range adds nothing (since 2026-12-15; it was two-sided)",
  },
};

const NO_DIMS: readonly ContinuousDimView[] = [];

/** Every continuous dim the kernel LISTS — a trained payload lists every
 *  dim its study probed, inert or live, in registry order; the neutral
 *  kernel lists none. */
export function listedDims(kernel: KernelView | null): readonly ContinuousDimView[] {
  return kernel?.dims ?? NO_DIMS;
}

/** The continuous dims that carry weight — the ones the blend scales the
 *  confidence by, in registry order. */
export function activeContinuousDims(
  kernel: KernelView | null,
): readonly ContinuousDimView[] {
  return listedDims(kernel).filter((d) => isOn(d.weight));
}

export function hasContinuousKernels(kernel: KernelView | null): boolean {
  return activeContinuousDims(kernel).length > 0;
}

/** One continuous dim's live weight — 0 when inert or not listed. */
export function continuousDimWeightOf(kernel: KernelView | null, name: string): number {
  const w = listedDims(kernel).find((d) => d.name === name)?.weight;
  return typeof w === "number" && Number.isFinite(w) && w > 1e-9 ? w : 0;
}

/** One kernel family's LIVE dims, in registry order. */
export function liveDimsOfFamily(
  kernel: KernelView | null,
  family: ContinuousKernelName,
): readonly ContinuousDimView[] {
  return activeContinuousDims(kernel).filter((d) => dimFamily(d.name) === family);
}

/** The dims a scope's kernel table shows: every dim the security type's
 *  pipelines publish PLUS any dim the kernel lists from outside that
 *  vocabulary (a payload trained elsewhere), in registry order, each
 *  with the kernel's weight (0 = not listed / inert). */
export function scopeDims(
  kernel: KernelView | null,
  secType: string,
): ContinuousDimView[] {
  const weights = new Map(listedDims(kernel).map((d) => [d.name, d.weight] as const));
  const names = new Set<string>([
    ...dimsForSecType(secType).map((m) => m.name),
    ...weights.keys(),
  ]);
  return sortDimNames([...names].map((name) => ({ name, weight: weights.get(name) ?? 0 })));
}

/** "valuation.pe 0.5" — one dim's face. */
export function fmtDim(d: { name: string; weight: number }): string {
  return `${d.name} ${fmtLevel(d.weight)}`;
}

/** "valuation.pe 0.5 · risk.roof_floor_gap.slope_60d 2" — the live
 *  continuous dims' one-line face (the trainer's `continuous{…}` face
 *  without its braces); "" when none is live. */
export function fmtContinuous(kernel: KernelView | null): string {
  return activeContinuousDims(kernel).map(fmtDim).join(" · ");
}

// ---------------------------------------------------------------------------
//  One-line faces
// ---------------------------------------------------------------------------

/** One line for the whole kernel set — the gate face + the history's
 *  live cells + the amplification ("gate{…} t-1{buy 1 · sell 0.5}
 *  t-2:max{sell 2} amp 1", the trainer's _fmt_kernel face) + the live
 *  continuous dims ("continuous{…}"), then, when they apply, the custom
 *  rules' gate-only note and the legacy-history projection note. */
export function fmtKernel(
  kernel: KernelView | null,
  families?: readonly string[],
): string {
  if (kernel == null) return "neutral (naive gate, history off)";
  // The family dims (a rules-only family carries none; a dim key —
  // `custom:<sub_type>` / `compounding:<family>` — is not a family),
  // then the map's dim keys sorted — a stored `custom` family key is
  // ignored like the blend ignores it.
  const familyNames = (families ?? Object.keys(kernel.gate))
    .filter((f) => isGateFamily(f) && !f.includes(":"));
  const dimKeys = Object.keys(kernel.gate).filter((k) => k.includes(":")).sort();
  const names = [...familyNames, ...dimKeys];
  const parts = [`gate{${fmtWeights(kernel.gate, names)}}`];
  const history = fmtHistory(kernel);
  if (history) parts.push(history);
  parts.push(`amp ${fmtLevel(kernel.amplify)}`);
  const continuous = fmtContinuous(kernel);
  if (continuous) parts.push(`continuous{${continuous}}`);
  if (dimKeys.some((k) => k.startsWith("custom:"))) parts.push("[custom: rules only]");
  if (hasLegacyHistory(kernel)) parts.push("[legacy per-family history, projected]");
  return parts.join(" ");
}

/** {family: weight / Σ weights} — each family's share of the gate (all 0
 *  when every weight is 0: the gate never fires). */
export function sharesOf(weights: Record<string, number>): Record<string, number> {
  const total = Object.values(weights).reduce((a, w) => a + w, 0);
  const out: Record<string, number> = {};
  for (const [f, w] of Object.entries(weights)) {
    out[f] = total > 0 ? w / total : 0;
  }
  return out;
}

/** One chip of the strategy page's kernels line — a kernel's state in a
 *  few words. `live`: the kernel shapes the run's decisions (the chip
 *  renders filled); an inert kernel reads outlined. */
export interface KernelChip {
  key: "gate" | "history" | "amplify" | ContinuousKernelName;
  label: string;
  value: string;
  live: boolean;
  /** Set on the history chip when its rows are projected legacy rows. */
  legacy?: boolean;
  /** The history chip's live cells — one entry per (lag day, descriptor)
   *  carrying weight, by lag day (the tooltip prints each with its
   *  weights under its descriptor). */
  cells?: readonly HistoryDayView[];
  /** A continuous kernel chip: the dims the kernel LISTS under the family
   *  (a v11 payload: every dim its study probed, inert ones too; a v8–v10
   *  payload: the one dim its block named) — the tooltip prints each with
   *  its weight. */
  dims?: readonly ContinuousDimView[];
}

/** The strategy page's kernels line from the DISPLAYED run's params —
 *  one chip each for the gate, the history, the amplification and the
 *  three continuous kernel families (a family chip names its live dims
 *  with their weights, or reads `0` — the weight — when none is live).
 *  The gate is always live (the action source); the amplification shapes
 *  nothing without a history, so it is live only when the history is. */
export function kernelChips(
  kernel: KernelView | null,
  families: readonly string[],
): KernelChip[] {
  const historyOn = hasHistory(kernel);
  const cells = [...historyCellsOf(kernel).values()];
  const legacy = hasLegacyHistory(kernel);
  const dims = gateDimsOf(kernel, families);
  const inGate = dims.filter((d) => isOn(d.weight)).length;
  return [
    {
      key: "gate",
      label: "gate",
      value: kernel != null && Object.keys(kernel.gate).length > 0
        ? `${inGate} / ${dims.length} dims`
        : `naive · ${dims.filter((d) => d.kind === "family").length} families`,
      live: true,
    },
    {
      key: "history",
      label: "history",
      value: historyOn
        ? `${cells.length} cell${cells.length === 1 ? "" : "s"} · ${descriptorsOf(cells).join(", ")}`
        : "off",
      live: historyOn,
      legacy: legacy || undefined,
      cells: historyOn ? cells : undefined,
    },
    {
      key: "amplify",
      label: "amplify",
      value: `×${fmtLevel(kernel?.amplify ?? 1)}`,
      live: historyOn,
    },
    ...CONTINUOUS_KERNEL_ORDER.map((family): KernelChip => {
      const listed = listedDims(kernel).filter((d) => dimFamily(d.name) === family);
      const live = listed.filter((d) => isOn(d.weight));
      return {
        key: family,
        label: family,
        value: live.length > 0
          ? live.map((d) => `${dimShort(d.name)} ${fmtLevel(d.weight)}`).join(" · ")
          : "0",
        live: live.length > 0,
        dims: listed,
      };
    }),
  ];
}

// ---------------------------------------------------------------------------
//  Number formats of the trainer's grades
// ---------------------------------------------------------------------------

/** The typographic minus ("−0.446") — negative numbers read as a sign,
 *  not a hyphen. */
function minus(s: string): string {
  return s.startsWith("-") ? `−${s.slice(1)}` : s;
}

/** Fixed-width number ("0.861"); null / undefined / non-numeric → "n/a". */
export function fmtNum(v: unknown, digits = 3): string {
  if (v === null || v === undefined || v === "") return "n/a";
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? minus(n.toFixed(digits)) : "n/a";
}

/** A fraction as a percentage ("11.9%"); missing → "n/a". */
/** A fold's TRAINING WINDOW as one string (2026-12-17): `start → end`
 *  when the fold carries its window's start date, the through date alone
 *  on runs recorded before it (the start rides the fold record only
 *  since then). */
export function fmtTrainWindow(
  fold: { train_start?: string | null; trained_through?: string | null },
): string {
  return fold.train_start
    ? `${fold.train_start} → ${fold.trained_through ?? ""}`
    : (fold.trained_through ?? "—");
}

export function fmtPct(v: unknown, digits = 1): string {
  if (v === null || v === undefined || v === "") return "n/a";
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? minus(`${(n * 100).toFixed(digits)}%`) : "n/a";
}

// ---------------------------------------------------------------------------
//  The active kernel of a config key
// ---------------------------------------------------------------------------

export type KernelSource = "trained" | "default";

export interface ActiveKernel {
  /** The kernel the next run blends with. */
  kernel: KernelView | null;
  source: KernelSource;
  /** Where the kernel comes from, in words. */
  note: string;
}

/** The kernel the NEXT run of `strategyName` blends with — the loader's
 *  precedence (config.py resolve_kernel): the latest trained row's kernel,
 *  else the neutral kernel. A default row stores only the algo's own
 *  DEFAULT_PARAMS and carries no kernel block, so an untrained key
 *  settles to the code default. A trained row from the REMOVED
 *  weight-matrix trainer (a legacy `comb` block) resolves to the neutral
 *  kernel too — the matrix setup is gone. `secType` picks the scope's
 *  default curve where a v8–v10 block names none. */
export function activeKernel(
  trained: TrainConfigRow | null,
  strategyName: string,
  secType?: string,
): ActiveKernel {
  const families = familiesOfStrategyName(strategyName);
  if (trained && isParamsRecord(trained.params)) {
    const kernel = parseKernel(trained.params.kernel, secType);
    if (kernel) {
      return {
        kernel: { ...kernel, gate: gateWeightsOf(kernel, families) },
        source: "trained",
        note: `trained row ${trained.start_date ? fmtDate(trained.start_date) : "?"}`,
      };
    }
    if (isParamsRecord(trained.params.comb)) {
      return {
        kernel: null,
        source: "default",
        note: "the trained row predates the kernel trainer (a legacy matrix row) — the neutral kernel applies",
      };
    }
  }
  return {
    kernel: null,
    source: "default",
    note: "no trained row — the neutral kernel (the code default)",
  };
}

/** Why the continuous dims are inert, in the trainer's own words — the
 *  verdict inside Stage C's block of a run recorded since the dims
 *  sweep (2026-12-14, every dim a rule; persisted under the report key
 *  `continuous`): how many dim-weight evaluations over how many dims
 *  were graded against the all-inert point and how the best of them
 *  scored. A run recorded while the stage was an exhaustive grid
 *  (the key `today`) reads the same way over its combinations. Null when
 *  there is no verdict or the stage's dims are live — live weights
 *  speak for themselves. */
export function continuousVerdict(stage: TrainStageBlock | null | undefined): string | null {
  const dims = stage?.continuous;
  if (dims) {
    if (dims.skipped) return dims.skipped;
    if ((dims.n_live ?? 0) > 0) return null;
    const best = dims.best;
    const inert = dims.inert;
    const scored = best && inert
      ? ` (best Calmar ${fmtNum(best.calmar)} vs all-inert ${fmtNum(inert.calmar)})`
      : "";
    const levels = (dims.levels ?? []).map(fmtLevel).join(" / ");
    return `${dims.n_evals ?? 0} dim-weight evaluations over ${dims.dims?.length ?? 0} dims`
      + `${levels ? ` (weights ${levels})` : ""}, none beat all-inert${scored}`;
  }
  const today = stage?.today;
  if (!stage || !today) return null;
  if (today.skipped) return today.skipped;
  if ((today.n_live ?? 0) > 0) return null;
  const best = today.best;
  const inert = today.inert;
  const scored = best && inert
    ? ` (best Calmar ${fmtNum(best.calmar)} vs all-inert ${fmtNum(inert.calmar)})`
    : "";
  return `${today.n_points ?? 0} valuation × risk × position combinations tried, none beat all-inert${scored}`;
}

/** Which history space a Stage B swept — read off its block's coordinate
 *  count (Python search.py: `len(coords)`):
 *    "tensor"  — since 2026-12-15's narrowing, the SEARCHED descriptor
 *                tensor: 10 lag days × count / total / max × buy / sell
 *                = 60 cells;
 *    "tensor5" — earlier on 2026-12-15, all five descriptors: 100 cells;
 *    "matrix"  — 2026-12-14, the day-potential matrix: 5 lag days ×
 *                buy / sell = 10 day weights (the total descriptor alone);
 *    "family"  — before, a weight per (lag, family): 5 lag days × the
 *                gate's families (70 at 14 families).
 *  `trials` — the run's own rows — settles the overlaps: a two-family
 *  run on the per-family space counts 10 and a twelve-family one 60, and
 *  their history rows are projected legacy rows. Null when the run
 *  recorded no block. The step tile and the Training Logs' panel then
 *  describe what that run actually swept, never the current method. */
export type HistorySpace = "family" | "matrix" | "tensor5" | "tensor";

export function historySpaceOf(
  block: TrainStageBlock | null | undefined,
  trials?: readonly TrainTrialRow[],
): HistorySpace | null {
  if (!block || block.n_coordinates === undefined || block.n_coordinates === null) return null;
  const legacy = trials?.some((t) => hasLegacyHistory(parseKernel(t.kernel))) ?? false;
  if (block.n_coordinates === SEARCHED_HISTORY_CELLS && !legacy) return "tensor";
  if (block.n_coordinates === HISTORY_CELLS) return "tensor5";
  if (block.n_coordinates === 10 && !legacy) return "matrix";
  return "family";
}

/** A Stage C recorded while the stage was an exhaustive grid (2026-12-14,
 *  before every dim became a rule): its report carries the grid's
 *  `today` verdict, not the dims sweep's `continuous` one. The Training
 *  Logs then describe the grid that run actually ran. */
export function isGridScaling(block: TrainStageBlock | null | undefined): boolean {
  return !!block && !block.continuous && !!block.today;
}

const FOUR_STEP_LEVELS: ReadonlySet<number> = new Set(KERNEL_WEIGHT_LEVELS);

/** A Stage A recorded before the nine-step signal weights (2026-12-14 —
 *  a signal's gate weight then moved in 0 / 0.5 / 1 / 2, the history
 *  days' vocabulary): true when the trials carry gate weights and every
 *  one sits in that four-step set. A run on the nine steps always
 *  evaluates the quarter levels, so it reads false. */
export function isFourStepGate(trials: readonly TrainTrialRow[]): boolean {
  const gates = trials.map((t) => (isParamsRecord(t.kernel) && isParamsRecord(t.kernel.gate)
    ? Object.values(t.kernel.gate)
    : []));
  if (!gates.some((g) => g.length > 0)) return false;
  return gates.every((g) => g.every((w) => typeof w === "number" && FOUR_STEP_LEVELS.has(w)));
}

// ---------------------------------------------------------------------------
//  Display metadata — the choices, the fixed params, the training steps
// ---------------------------------------------------------------------------

/** The closed vocabulary of a history cell's weight and a continuous
 *  dim's weight. */
export const KERNEL_LEVELS_TEXT: string = KERNEL_WEIGHT_LEVELS
  .map((l) => fmtLevel(l))
  .join(" · ");

/** "0 · 0.25 · 0.5 · 0.75 · 1 · 1.25 · 1.5 · 1.75 · 2" — the closed
 *  vocabulary of a SIGNAL's gate weight (the custom rules + the
 *  Short-Term Movs families). */
export const SIGNAL_LEVELS_TEXT: string = SIGNAL_WEIGHT_LEVELS
  .map((l) => fmtLevel(l))
  .join(" · ");

/** True when a run was trained by the HIERARCHICAL staged search — the
 *  run header's statics snapshot carries the method tag (pre-staged rows
 *  carry no statics, and their trials carry no stage codes). */
export function isStagedRun(run: TrainRunRow | null): boolean {
  return run?.statics?.method === "hierarchical";
}

export const KERNEL_INFO = {
  title: "Convolution kernels",
  description:
    "The strategy's one trained param. Two kinds of kernel: EVENT kernels read the signals' sparse events and are the only ACTION sources; " +
    "CONTINUOUS kernels read dense daily series and only scale a decision the gate already made.\n" +
    "THE GATE (event) reads today over its DIMS: gate = Σ g_d·sig_d[t] / Σ g_d — the Short-Term Movs families, the INDIVIDUAL custom rules " +
    "(the Signals → Custom page's positive rules, custom:<sub_type>) and the CO-FIRE dims (compounding:<family> — the family's signal on a day-side " +
    "where at least two families fire the same side) the kernel's map names — only the gate triggers an action, " +
    "and only when |gate| ≥ the dust threshold (5). Each dim's weight moves in nine steps: 0 / 0.25 / 0.5 / 0.75 / 1 / 1.25 / 1.5 / 1.75 / 2.\n" +
    "THE HISTORY (event) is a DESCRIPTOR TENSOR: one cell per lag day t-1..t-10 × descriptor × buy / sell. A lag day carries five per-side readings over the accumulated families' signals on that bar — " +
    "any (did the side fire), count (the fired families' gate weight, % of the gate total), total (their gate-weighted confidence — the day potential), mean and max (the fired signals' average and strongest confidence); " +
    "the custom rules are never accumulated (a day-0 trigger). " +
    "hist = Σ_cells (w⁺·buy_reading[t−lag] − w⁻·sell_reading[t−lag]) / Σ_cells (w⁺ + w⁻). The history may carry a value on any bar but never acts alone. " +
    "When the gate fires and the history AGREES with its side, it amplifies the gate: conf = clip(gate + amplify·hist, ±100); " +
    "when the gate DISAGREES, it nullifies the history and fires on its own weight.\n" +
    "THE CONTINUOUS KERNELS read today only and SCALE that confidence — they never fire an action, never cancel one and never enter a day's potentials. " +
    "EVERY DIM IS A RULE: each valuation curve (the PE, the PE ratio, the equity-bond premium), each roof/floor risk curve (four slopes, four range positions) " +
    "and the position is its own dim with its own weight. A valuation dim reads its curve's own-history percentile rank — cheap scales the BUY up and the SELL down, dear the other way; " +
    "a risk dim reads its curve's rank — the curve's high end (its risk reading) scales the BUY down and the SELL up; " +
    "the POSITION dim reads the strategy's own rolling holding — the book it would hold with this dim inert — against its trailing-252-bar peak, and only its LIGHT side (since 2026-12-15): a light book scales the BUY down and the SELL up, a book at or above the middle adds nothing. " +
    "Each live dim adds its tilt to one tilt (weight × score; the position: weight × min(score, 0)); conf × (1 + tilt) on a BUY, conf × (1 − tilt) on a SELL, so a tilt can scale a confidence down but never flip its side. " +
    "Each dim has a weight; 0 is inert — the default, until the trainer adopts it.\n" +
    "A history cell's weight and a continuous dim's weight move in 0 / 0.5 / 1 / 2; the amplification in 0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2. " +
    "The neutral kernel (every gate weight 1.0, history off, every continuous dim inert) is the plain equal-weight blend — what an untrained portfolio runs.\n" +
    "The CUSTOM rules (the Signals → Custom page's tier) ride the GATE as a today-only family: they weigh in at t and are never a history input.\n" +
    "The trainer searches the kernels HIERARCHICALLY: Stage A the gate weights alone (history off — which families carry independent information), " +
    "Stage B the history tensor's 100 cells at the frozen gate (does history demonstrate additional value), " +
    "Stage C calibrates the confidence scalers: the amplification over its grid at the dims inert, then the continuous dims' sweeps at that amplification, then the amplification again at the chosen dims.",
} as const;

export interface FixedParamSpec {
  readonly key: string;
  readonly note: string;
}

/** The FIXED params every kernel set is graded at — never searched
 *  (evaluate.KernelStudy.eval_params). */
export const FIXED_PARAM_KEYS: readonly FixedParamSpec[] = [
  {
    key: "conf_threshold",
    note: "blend dust gate — zeroes |conf| below it (the production constant, never searched)",
  },
  {
    key: "min_holding_period",
    note: "engine SELL gate: bars since the last BUY (the strategy's own default, never searched)",
  },
];

/** Display mirror of the two production constants — read only where no
 *  stored row carries them (a default row stores the algo's own
 *  DEFAULT_PARAMS only). Python: _algo.tuning.SIGNAL_CONFIDENCE_THRESHOLD
 *  and strategy.singleton_trading STRATEGY_PARAMS["min_holding_period"]. */
export const FIXED_PARAM_DEFAULTS: Readonly<Record<string, number>> = {
  conf_threshold: 5.0,
  min_holding_period: 5,
};

/** The UNTRAINED default config payload — what a config key with no
 *  stored row resolves and runs: the NEUTRAL kernel (empty gate map =
 *  every family 1.0, history off, amplification 1, no continuous dim,
 *  the signal normalization on at its floor) at the two fixed execution
 *  params. Display mirror of the Python truth, read only where no stored
 *  row carries params — a key "not yet run nor trained" (a portfolio key
 *  never gains a default row: ensure_default_config writes under family
 *  names only). Python: _kernel/config.py DEFAULT_KERNEL.params_dump()
 *  (the unchanged v9 neutral payload, PARAMS_VERSION_NEUTRAL) +
 *  _kernel/train/evaluate.py's fixed execution params. */
export const NEUTRAL_DEFAULT_PARAMS: Readonly<Record<string, unknown>> = {
  conf_threshold: FIXED_PARAM_DEFAULTS.conf_threshold,
  min_holding_period: FIXED_PARAM_DEFAULTS.min_holding_period,
  params_version: 9,
  kernel: {
    enabled: true,
    gate: {},
    history: [],
    amplify: 1,
    normalize: { enabled: true, floor: 0.75 },
  },
};

/** What each training step does — the tiles' popovers (the method lives in
 *  _kernel/train/: the HIERARCHICAL staged search — the gate establishes
 *  signal quality, the history must demonstrate additional value at the
 *  frozen gate, and the confidence scalers are then calibrated last;
 *  optimized together the history could compensate for a weak gate, a
 *  complicated winner riding interactions that do not generalize). A
 *  tile's popover heading is its own step tag, so one description serves
 *  the six-step strip and the seven-step one of runs recorded before the
 *  two scaler stages merged (2026-12-14). */
export const TRAINING_STEP_INFO = {
  baselines: {
    description:
      "Two reference kernel sets are graded first on the training span: the gate-only naive kernel (the production default — " +
      "today's equal-weight blend, no temporal memory) and the full-naive kernel (every lag day's total-confidence buy / sell reading at weight 1.0 — t-1..t-10 — " +
      "amplification 1.0, the unshaped temporal sum). The gate-only naive SEEDS Stage A (the search starts on the trading, drawdown-feasible production " +
      "default); the full-naive is the reference the staged search has to beat.\n" +
      "Each candidate is scored by Calmar (total return ÷ worst peak-to-trough loss, hard rule: the worst loss stays under 25%) — " +
      "one deterministic backtest per candidate, same fetched data, same engine.",
  },
  stageGate: {
    description:
      "Family SELECTION — the highest-priority decision. Coordinate sweeps over the GATE weights alone (each family weight moves " +
      "through the nine steps 0 / 0.25 / 0.5 / 0.75 / 1 / 1.25 / 1.5 / 1.75 / 2) with the history completely OFF: which families carry useful INDEPENDENT information at t. " +
      "A family zeroed here does not participate in the blend. The custom rules have their own gate coordinate — they are a gate action source " +
      "and never a history input.\n" +
      "The gate is optimized first and alone so it establishes the underlying signal quality — the history is not yet " +
      "allowed to compensate for a weak gate. The sweep mechanics: every weight else held fixed while one moves; a strictly " +
      "better Calmar commits; several passes (a later pass re-tries a coordinate in the new context); a tie keeps the current value.",
  },
  stageHistory: {
    description:
      `TEMPORAL STRUCTURE — the Stage-A gate is FROZEN and the HISTORY kernel's DESCRIPTOR TENSOR sweeps: ${SEARCHED_HISTORY_CELLS} cells, the buy and the sell ` +
      "weight of each lag day t-1..t-10 under each of the three searched descriptors count / total / max (each weight through 0 / 0.5 / 1 / 2). A lag day's readings are already aggregated by the gate — " +
      "over the gate's families' signals on that bar: the signal count (count), the total confidence (total — the day potential) and the strongest single signal's confidence (max) — so the stage asks per cell, not per family: does a recent BUY or SELL climate add predictive value " +
      "over the gate alone. (The registry also lists any / mean — did the side fire, the fired signals' average confidence; a kernel trained on 2026-12-15 before they were retired from the search still names them. It was ten day weights on five lag days — the day-potential matrix, 2026-12-14, the total descriptor alone — and a weight per (lag, family) before that.) " +
      "The stage seeds from the better of the Stage-A winner and that same gate with the naive history " +
      "switched on (every lag day's total reading at weight 1).\n" +
      "If no cell improves the loss, the history stays OFF — the honest result that history demonstrates no additional value for this portfolio.",
  },
  stageAmplify: {
    description:
      "AMPLIFICATION — gate + history FROZEN, the factor sweeps its calibration grid 0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2: how hard " +
      "an agreeing history pushes the blended confidence (conf = clip(gate + amplify·hist, ±100) — and through qty = confidence, " +
      "the BUY size). Optimized LAST: the right range depends on the confidence distribution the first two stages produce. " +
      "Runs recorded before 2026-12-14 — the amplification and the continuous kernels are one Stage C scaling stage since.",
  },
  stageToday: {
    description:
      "CONTINUOUS KERNELS — the Stage-C decision structure (gate, history, amplification) is FROZEN and the continuous kernels' weights sweep " +
      "0 / 0.5 / 1 / 2, over the kernels whose source this study's frames carry: VALUATION (cheap scales the BUY up and the SELL down, dear " +
      "the other way), RISK (low risk scales the BUY up and the SELL down, high risk the other way) and POSITION (a light book encourages the BUY, a full one the " +
      "SELL — the strategy's own rolling holding against its trailing peak).\n" +
      "They only SCALE the confidence the frozen kernels produced (conf × (1 ± tilt)): they never fire an action, never flip a side and never " +
      "enter the history. No weight improves the loss → they all stay inert (0) — the untrained default, and then the Stage-C winner " +
      "stands. The stage needs source data: without a valuation / risk curve on the frames it is skipped and the winner is unchanged. " +
      "Runs recorded before 2026-12-14 (the stage was then called Stage D · Today).",
  },
  stageScaling: {
    description:
      "SCALING — the last stage (since 2026-12-14; it was two steps, the amplification and then the continuous kernels). Gate + history FROZEN, every " +
      "CONFIDENCE SCALER is calibrated: the amplification factor first over its grid at the continuous dims inert (0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2 " +
      "— how hard an agreeing history pushes the blended confidence), then the continuous DIMS' coordinate sweeps at that amplification (each dim's weight " +
      "through 0 / 0.5 / 1 / 2, up to three passes), then the amplification again at the chosen dims. The amplification blocks always run; the dims sweep " +
      "takes the budget the earlier stages left (the default budget fits it whole).\n" +
      "EVERY DIM IS A RULE: each valuation curve (the PE, the PE ratio, the equity-bond premium), each roof/floor risk curve and the position is its own " +
      "dim. A valuation dim (cheap scales the BUY up and the SELL down, dear the other way), a risk dim (the curve's high end scales the BUY down and the SELL up) and the " +
      "POSITION dim (its LIGHT side only since 2026-12-15 — a light book scales the BUY down and the SELL up, a book at or above the middle adds nothing; the strategy's own rolling holding against its trailing peak, read off the book it would hold with the dim inert) only SCALE the " +
      "confidence the frozen kernels produced (conf × (1 ± tilt)): they never fire an action, never flip a side and never enter the history. " +
      "No dim move beats the all-inert point → the continuous kernels stay inert (0) — the untrained default. A dim with no source curve on the " +
      "study's frames gets no coordinate. (Runs recorded earlier on 2026-12-14 graded an exhaustive grid over the three continuous kernels instead — " +
      "every valuation × risk × position combination, 64 points.)",
  },
  grade: {
    description:
      "The staged search's winner and the gate-only baseline are each graded on the test span — a later part of the " +
      "history the search never used — by Calmar, with the official risk score as tiebreak.",
  },
  shipGate: {
    description:
      "The trained kernels ship only if they strictly beat the gate-only baseline on the test span (Calmar loss, then " +
      "official risk) — the final arbiter that the history (and the whole search) added test-span value. On a pass the kernels " +
      "are saved as the config for these securities and a real strategy run follows. On a fail nothing is written and the portfolio " +
      "keeps its current config (the neutral kernel, or whatever an earlier training shipped).",
  },
  // The WALK-FORWARD protocol's two tiles (runs recorded since
  // 2026-12-16 — `report.walkforward` present): the Grade tile lists the
  // folds, the Ship gate tile grades the stitched walk with the decay.
  gradeWalk: {
    description:
      "THE WALK-FORWARD TEST. The first 5 years (1260 trading rows) are the burn-in — fold 0 trains on them (baselines → Stage A → B → C) — " +
      "then every 60 rows is a TEST BLOCK decided by the fold trained on everything before it (the previous fold's winner re-swept on the " +
      "prefix the new boundary added). Trading starts at the first boundary: the test record is ONE book from a flat start there " +
      "through the latest bar with the kernel swapped every block — the stitched walk. The table lists every fold: the date it trained " +
      "through, its training grade, and what its kernel earned on the block it had not seen — with BETA (the underlying's own buy-and-hold " +
      "gap over the block, the market chords) and ALPHA (test PnL − beta, the extra profit from trading the fluctuation) beside the " +
      "gate-only baseline's own PnL. The last fold trains through the latest bar — its kernel is the one that would ship.\n" +
      "THE ALPHA/BETA GRADING (2026-12-16, user-directed \"find the gap of the curve t+1 to t+60, then it is the baseline; if it sees " +
      "continuous drop, alpha at zero is already the biggest win\"): a 60-row block's raw PnL is mostly the market's move, so the grade " +
      "is the α Calmar — alpha PnL over the strategy's REAL drawdown. In a continuously falling block a flat book sits at the alpha " +
      "ceiling (+|gap|, pure avoidance); a fully-invested book earns alpha 0 — it merely matched holding. Positive alpha in a rising " +
      "block is capture above holding. The constraint stays on the real drawdown (≤ 25%) and the no-trade refusal on the strategy's own " +
      "trade count.\n" +
      "Training stops being one span (every fold has its own) and test stops being one holdout tested as a whole: it is each block's decision in " +
      "sequence, made by a kernel that had not seen the rows. Only the incremental is computed — the signals are packed once, a kernel's " +
      "confidence column is blended once, the engine carries its state across boundaries (the tally under the table).",
  },
  shipGateWalk: {
    description:
      "The gate under the walk-forward: the stitched walk against the gate-only baseline (the untrained equal-weight blend on the same " +
      "rows) on the EXPONENTIAL-DECAY grade — each day's PnL weighs 2^(−age / half-life) from the latest bar (default half-life 126 trading " +
      "days): the most recent blocks are the heaviest, the burn-in years (under the final kernel) the lightest. THE GRADE IS THE α CALMAR " +
      "(alpha PnL — the book less the market chords — over the real drawdown; the loss/calmar on these tiles grade alpha, the raw return " +
      "and DD faces stay beside them). The CI binds on the stationary α ANNUALIZED return (the winner's test book less the market chords " +
      "vs zero — does the trading beat buy-and-hold), with the Δ-vs-naive rows kept as evidence; the point rule compares the α losses, " +
      "then official risk. ADVISORY since 2026-12-16 (user-directed \"ship on every training\"): the kernels ship on every completed " +
      "study and the verdict rides as evidence.",
  },
  // The pre-staged flat sweep's tiles (runs recorded before the staged
  // search) keep their four-step descriptions.
  sweep: {
    description:
      "Coordinate sweeps over ALL the kernels together (the pre-staged method — one weight moves, the rest held fixed; a strictly " +
      "better Calmar commits). Runs recorded before 2026-12-12 used this flat order; the staged search (Stage A gate → Stage B " +
      "history → Stage C scaling) replaced it.",
  },
} as const;
