/**
 * kernels — the display side of the strategy's ONE trained param: the
 * CONVOLUTION KERNELS over the portfolio's signal families (2026-12-12,
 * user-directed — the pairwise weight matrix is removed).
 *
 * Shape: one GATE kernel (a weight per family, applied at t) + FIVE
 * HISTORY 1-D kernels (one per lag t-1..t-5, a weight per family) + the
 * AMPLIFICATION factor. Each day the gate score is Σ g_f·sig_f[t]; the
 * gate ALONE decides whether a signal fires (|gate| ≥ the dust threshold
 * 5 — 2026-12-14 gate control). An agreeing history score amplifies a
 * fired gate (conf = clip(gate + amplify·hist)); a disagreeing gate
 * nullifies the history and fires alone. Kernel weights move in
 * KERNEL_WEIGHT_LEVELS (0 / 0.5 / 1 / 2). The NEUTRAL kernel — the naive
 * gate (every family 1.0), history off — is the plain equal-weight blend:
 * the production default and what an untrained portfolio runs.
 *
 * Plus the THREE TODAY KERNELS (2026-12-13, user-directed "only Today"):
 * VALUATION / RISK / POSITION scale the confidence the gate + history
 * decided, reading today only (conf × (1 ± tilt) — a cheap valuation, a
 * low risk and a light book encourage the BUY and discourage the SELL, the
 * opposite states the other way), clamped to [threshold, 100] on the
 * gate's side. They never fire an action, never cancel a fired one and
 * never enter a history lag kernel; each is inert at weight 0 (the
 * default). The CUSTOM rules join the gate as a today-only family.
 *
 * This module READS and LABELS stored kernels; it is never a source of
 * config values. The Python truth it mirrors:
 *   kernel shape + the neutral constructor + gate_weights_of:
 *     strategy/factors_and_algos/_kernel/config.py (KernelParams)
 *   the blend (gate / history / amplify / nullify / the today scale):
 *     strategy/factors_and_algos/_kernel/pipeline.py
 *   the hierarchical staged trainer (gate → history → amplify → today) +
 *     the OOS gate:
 *     strategy/factors_and_algos/_kernel/train/
 */
import {
  KERNEL_WEIGHT_LEVELS,
  type KernelPayload,
  type TrainConfigRow,
  type TrainRunRow,
} from "@/lib/api-client";
import { fmtDate } from "@/shared/datetime";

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

/** Narrow a stored payload to a kernel; null for anything else (a missing
 *  block, a legacy weight-matrix payload). */
export function parseKernel(v: unknown): KernelPayload | null {
  if (!isParamsRecord(v) || !isParamsRecord(v.gate)) return null;
  const gate: Record<string, number> = {};
  for (const [f, w] of Object.entries(v.gate)) {
    if (typeof w === "number" && Number.isFinite(w)) gate[f] = w;
  }
  const history: { lag: number; weights: Record<string, number> }[] = [];
  if (Array.isArray(v.history)) {
    for (const item of v.history) {
      if (!isParamsRecord(item) || typeof item.lag !== "number") continue;
      const weights: Record<string, number> = {};
      if (isParamsRecord(item.weights)) {
        for (const [f, w] of Object.entries(item.weights)) {
          if (typeof w === "number" && Number.isFinite(w)) weights[f] = w;
        }
      }
      history.push({ lag: item.lag, weights });
    }
  }
  const amplify = typeof v.amplify === "number" && Number.isFinite(v.amplify)
    ? v.amplify
    : 1.0;
  const kernel: KernelPayload = { gate, history, amplify };
  // The today kernels' blocks (absent on an all-inert kernel — the v7
  // payload). A block without a finite weight is not a block.
  const val = readWeightBlock(v.valuation);
  if (val) {
    kernel.valuation = { weight: val.weight, valuation_type: optCode(val.block, "valuation_type") };
  }
  const risk = readWeightBlock(v.risk);
  if (risk) {
    kernel.risk = {
      weight: risk.weight,
      risk_type: optCode(risk.block, "risk_type"),
      risk_sub_type: optCode(risk.block, "risk_sub_type"),
    };
  }
  const pos = readWeightBlock(v.position);
  if (pos) {
    kernel.position = { weight: pos.weight, window: optCode(pos.block, "window") };
  }
  return kernel;
}

/** A today kernel's stored block: its finite weight + the raw block (the
 *  curve / window codes ride along); null when it is not a weight block. */
function readWeightBlock(v: unknown): { weight: number; block: Record<string, unknown> } | null {
  if (!isParamsRecord(v) || typeof v.weight !== "number" || !Number.isFinite(v.weight)) return null;
  return { weight: v.weight, block: v };
}

/** A stored block's optional code (a curve type, a window) — a finite
 *  number, else left out (the reader sees `undefined`, never garbage). */
function optCode(block: Record<string, unknown>, key: string): number | undefined {
  const x = block[key];
  return typeof x === "number" && Number.isFinite(x) ? x : undefined;
}

/** Every gate weight is 1.0, no history kernel carries weight and no
 *  today kernel is live — the neutral kernel (the plain equal-weight
 *  blend). A live today kernel scales the confidence, so it is a trained
 *  kernel even on a naive gate with the history off. */
export function isNeutralKernel(kernel: KernelPayload | null): boolean {
  if (kernel == null) return true;
  const gws = Object.values(kernel.gate);
  const gateNaive =
    gws.length === 0 || gws.every((w) => Math.abs(w - 1) < 1e-9);
  const histOff = kernel.history.every(
    (k) => Object.values(k.weights).every((w) => Math.abs(w) < 1e-9),
  );
  return gateNaive && histOff && !hasTodayKernels(kernel);
}

// ---------------------------------------------------------------------------
//  The today kernels (valuation / risk / position)
// ---------------------------------------------------------------------------

export type TodayKernelName = "valuation" | "risk" | "position";

/** The today kernels in their display order — the payload's block keys. */
export const TODAY_KERNEL_ORDER: readonly TodayKernelName[] = ["valuation", "risk", "position"];

export interface TodayKernel {
  name: TodayKernelName;
  weight: number;
}

const NO_TODAY: readonly TodayKernel[] = [];

/** The today kernels that carry weight — the ones the blend scales the
 *  confidence by, in display order. An inert (weight 0) or absent block
 *  stays out: the v7 payload carries none, and all-inert IS the neutral
 *  kernel (Python KernelParams.today_weights keeps the 0s out too). */
export function activeTodayKernels(kernel: KernelPayload | null): readonly TodayKernel[] {
  if (kernel == null) return NO_TODAY;
  const out: TodayKernel[] = [];
  for (const name of TODAY_KERNEL_ORDER) {
    const w = kernel[name]?.weight;
    if (typeof w === "number" && Number.isFinite(w) && w > 1e-9) out.push({ name, weight: w });
  }
  return out;
}

export function hasTodayKernels(kernel: KernelPayload | null): boolean {
  return activeTodayKernels(kernel).length > 0;
}

/** One today kernel's live weight — 0 when inert or absent. */
export function todayWeightOf(kernel: KernelPayload | null, name: TodayKernelName): number {
  const w = kernel?.[name]?.weight;
  return typeof w === "number" && Number.isFinite(w) && w > 1e-9 ? w : 0;
}

/** "valuation 1.0 · position 0.5" — the live today kernels' one-line
 *  face (the trainer's `today{…}` face without its braces); "" when none
 *  is live. */
export function fmtToday(kernel: KernelPayload | null): string {
  return activeTodayKernels(kernel)
    .map((t) => `${t.name} ${t.weight.toFixed(1)}`)
    .join(" · ");
}

/** The per-family gate weights a blend applies — the mirror of Python
 *  KernelParams.gate_weights_of: an empty gate map is the naive gate over
 *  the selection; a family the gate does not name gets weight 0. */
export function gateWeightsOf(
  kernel: KernelPayload | null,
  families: readonly string[],
): Record<string, number> {
  const named = kernel != null && Object.keys(kernel.gate).length > 0;
  const out: Record<string, number> = {};
  for (const f of families) {
    const w = named ? kernel?.gate[f] : undefined;
    out[f] = typeof w === "number" && Number.isFinite(w) ? w : named ? 0 : 1;
  }
  return out;
}

/** The history kernels that carry at least one non-zero weight, sorted by
 *  lag — the ones the blend actually shifts for. */
export function activeLagKernels(
  kernel: KernelPayload | null,
): ReadonlyArray<KernelPayload["history"][number]> {
  if (kernel == null) return [];
  return kernel.history
    .filter((k) => Object.values(k.weights).some((w) => Math.abs(w) > 1e-9))
    .sort((a, b) => a.lag - b.lag);
}

/** "macd 1.0 · mov_rsi 0.5" — a weight map's one-line face, families in
 *  the given order. */
export function fmtWeights(
  weights: Record<string, number>,
  families?: readonly string[],
): string {
  const names = families ?? Object.keys(weights);
  return names
    .filter((f) => weights[f] !== undefined)
    .map((f) => `${f} ${(weights[f] ?? 0).toFixed(1)}`)
    .join(" · ");
}

/** One line for the whole kernel set — the gate face + the active lag
 *  faces + the amplification ("gate{…} t-1{…} amp 1.0", the trainer's
 *  _fmt_kernel face) + the live today kernels ("today{…}") and, when the
 *  gate names the custom rules, their gate-only note. */
export function fmtKernel(
  kernel: KernelPayload | null,
  families?: readonly string[],
): string {
  if (kernel == null) return "neutral (naive gate, history off)";
  const names = families ?? Object.keys(kernel.gate);
  const parts = [`gate{${fmtWeights(kernel.gate, names)}}`];
  for (const k of activeLagKernels(kernel)) {
    parts.push(`t-${k.lag}{${fmtWeights(k.weights, names)}}`);
  }
  parts.push(`amp ${kernel.amplify.toFixed(1)}`);
  const today = fmtToday(kernel);
  if (today) parts.push(`today{${today}}`);
  if ("custom" in kernel.gate) parts.push("[custom rides the gate only]");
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
  kernel: KernelPayload | null;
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
 *  kernel too — the matrix setup is gone. */
export function activeKernel(
  trained: TrainConfigRow | null,
  strategyName: string,
): ActiveKernel {
  const families = familiesOfStrategyName(strategyName);
  if (trained && isParamsRecord(trained.params)) {
    const kernel = parseKernel(trained.params.kernel);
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

// ---------------------------------------------------------------------------
//  Display metadata — the choices, the fixed params, the training steps
// ---------------------------------------------------------------------------

/** "0.0 · 0.5 · 1.0 · 2.0" — the closed vocabulary of a kernel weight. */
export const KERNEL_LEVELS_TEXT: string = KERNEL_WEIGHT_LEVELS
  .map((l) => l.toFixed(1))
  .join(" · ");

/** "0.25" / "1.5" — a level value without trailing zeros (toFixed(1)
 *  would round the amplification grid's quarter steps off). */
export function fmtLevel(v: number): string {
  return String(Number(v.toFixed(2)));
}

/** True when a run was trained by the HIERARCHICAL staged search — the
 *  run header's statics snapshot carries the method tag (pre-staged rows
 *  carry no statics, and their trials carry no stage codes). */
export function isStagedRun(run: TrainRunRow | null): boolean {
  return run?.statics?.method === "hierarchical";
}

export const KERNEL_INFO = {
  title: "Convolution kernels",
  description:
    "The strategy's one trained param: one gate kernel + five history 1-D kernels over the portfolio's signal families, " +
    "plus the amplification factor. Kernel weights move in 0 / 0.5 / 1 / 2; the amplification in " +
    "0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2.\n" +
    "The GATE kernel reads today: gate = Σ g_f·sig_f[t] — only a non-zero gate triggers an action. The HISTORY kernels read " +
    "the trailing five bars: hist = Σ_lag Σ_f h_lag,f·sig_f[t-lag] — the history may carry a value but never acts alone.\n" +
    "When the gate fires and the history AGREES with its side, the history amplifies the gate: conf = clip(gate + amplify·hist, ±100). " +
    "When the gate DISAGREES, it nullifies the history and fires on its own weight. " +
    "The neutral kernel (every gate weight 1.0, history off) is the plain equal-weight blend — what an untrained portfolio runs.\n" +
    "The TODAY KERNELS (2026-12-13) read today only and SCALE that confidence — they never fire an action and never enter a history kernel: " +
    "VALUATION (cheap scales the BUY up and the SELL down; dear the other way — the valuation curve's own-history percentile), " +
    "RISK (high risk scales the BUY down and the SELL up) and POSITION (an empty book encourages the BUY, a full one the SELL — the strategy's own " +
    "rolling holding against its trailing-252-bar peak). conf × (1 ± tilt), so a tilt can scale a confidence to zero but never flip its side. " +
    "Each has a kernel weight; 0 is inert — the default, until the trainer adopts it.\n" +
    "The CUSTOM rules (the Signals → Custom page's tier) ride the GATE as a today-only family: they weigh in at t and are never a history lag input.\n" +
    "The trainer searches them HIERARCHICALLY: Stage A the gate weights alone (history off — which families carry independent " +
    "information), Stage B the history weights at the frozen gate (does history demonstrate additional value), " +
    "Stage C the amplification (calibrated last against the confidence distribution), Stage D the today kernels' weights " +
    "(on that frozen decision structure).",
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

/** What each training step does — the tiles' popovers (the method lives in
 *  _kernel/train/, the HIERARCHICAL staged coordinate sweep: the gate
 *  establishes signal quality, the history must demonstrate additional
 *  value at the frozen gate, the amplification is calibrated last, the
 *  today kernels scale last of all — optimized together the history could
 *  compensate for a weak gate, a complicated winner riding interactions
 *  that do not generalize). */
export const TRAINING_STEP_INFO = {
  baselines: {
    title: "1 · Baselines",
    description:
      "Two reference kernel sets are graded first on the in-sample span: the gate-only naive kernel (the production default — " +
      "today's equal-weight blend, no temporal memory) and the full-naive kernel (every lag weight 1.0, amplification 1.0 — the " +
      "unshaped temporal sum). The gate-only naive SEEDS Stage A (the search starts on the trading, drawdown-feasible production " +
      "default); the full-naive is the reference the staged search has to beat.\n" +
      "Each candidate is scored by Calmar (total return ÷ worst peak-to-trough loss, hard rule: the worst loss stays under 25%) — " +
      "one deterministic backtest per candidate, same fetched data, same engine.",
  },
  stageGate: {
    title: "2 · Stage A · Families",
    description:
      "Family SELECTION — the highest-priority decision. Coordinate sweeps over the GATE weights alone (each family weight moves " +
      "through 0 / 0.5 / 1 / 2) with the history completely OFF: which families carry useful INDEPENDENT information at t. " +
      "A family zeroed here does not participate in the blend.\n" +
      "The gate is optimized first and alone so it establishes the underlying signal quality — the history kernels are not yet " +
      "allowed to compensate for a weak gate. The sweep mechanics: every weight else held fixed while one moves; a strictly " +
      "better Calmar commits; several passes (a later pass re-tries a coordinate in the new context); a tie keeps the current value.",
  },
  stageHistory: {
    title: "3 · Stage B · History",
    description:
      "TEMPORAL STRUCTURE — the Stage-A gate is FROZEN and the five history lag kernels sweep (each (lag, family) weight through " +
      "0 / 0.5 / 1 / 2; the decay arrangement adds a λ coordinate): which historical family/lag combinations provide incremental " +
      "predictive value over the gate alone. The stage seeds from the better of the Stage-A winner and that same gate with the " +
      "naive history switched on.\n" +
      "If no history weight improves the loss, the history stays OFF — the honest result that history demonstrates no additional " +
      "value for this portfolio.",
  },
  stageAmplify: {
    title: "4 · Stage C · Amplify",
    description:
      "AMPLIFICATION — gate + history FROZEN, the factor sweeps its calibration grid 0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2: how hard " +
      "an agreeing history pushes the blended confidence (conf = clip(gate + amplify·hist, ±100) — and through qty = confidence, " +
      "the BUY size). Optimized LAST: the right range depends on the confidence distribution the first two stages produce.",
  },
  stageToday: {
    title: "5 · Stage D · Today",
    description:
      "TODAY KERNELS — the Stage-C decision structure (gate, history, amplification) is FROZEN and the three today kernels' weights sweep " +
      "0 / 0.5 / 1 / 2, over the kernels whose source this study's frames carry: VALUATION (cheap scales the BUY up and the SELL down, dear " +
      "the other way), RISK (high risk scales the BUY down and the SELL up) and POSITION (an empty book encourages the BUY, a full one the " +
      "SELL — the strategy's own rolling holding against its trailing peak).\n" +
      "They only SCALE the confidence the frozen kernels produced (conf × (1 ± tilt)): they never fire an action, never flip a side and never " +
      "feed a history lag kernel. No weight improves the loss → they all stay inert (0) — the untrained default, and then the Stage-C winner " +
      "stands. The stage needs source data: without a valuation / risk curve on the frames it is skipped and the winner is unchanged.",
  },
  grade: {
    title: "6 · Grade",
    description:
      "The staged search's winner and the gate-only baseline are each graded on the out-of-sample span — a later part of the " +
      "history the search never used — by Calmar, with the official risk score as tiebreak.",
  },
  shipGate: {
    title: "7 · Ship gate",
    description:
      "The trained kernels ship only if they strictly beat the gate-only baseline on the out-of-sample span (Calmar loss, then " +
      "official risk) — the final arbiter that the history (and the whole search) added out-of-sample value. On a pass the kernels " +
      "are saved as the config for these securities and a real strategy run follows. On a fail nothing is written and the portfolio " +
      "keeps its current config (the neutral kernel, or whatever an earlier training shipped).",
  },
  // The pre-staged flat sweep's tiles (runs recorded before the staged
  // search) keep their four-step descriptions.
  sweep: {
    title: "2 · Sweep",
    description:
      "Coordinate sweeps over ALL the kernels together (the pre-staged method — one weight moves, the rest held fixed; a strictly " +
      "better Calmar commits). Runs recorded before 2026-12-12 used this flat order; the staged search (Stage A gate → Stage B " +
      "history → Stage C amplify → Stage D today) replaced it.",
  },
} as const;
