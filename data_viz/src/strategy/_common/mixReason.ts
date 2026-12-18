/**
 * Mixed-mode signal_reason parser (shared).
 *
 * signal_reason prefixes:
 * - "__MIX__<json>__<human-readable>" — mixed mode. The JSON carries
 *   per-algo contributions (the kernel comb's gate shares × each family's
 *   raw signal) plus — when the kernel comb wrote its evidence columns —
 *   the kernel decision state, so any tooltip (the action marker tooltip,
 *   the DecisionTable's structured breakdown) can render one row per
 *   family + the gate / history verdict, the history's lagged cell
 *   READINGS (per descriptor — any / count / total / mean / max) and one
 *   row per LIVE CONTINUOUS DIM (every dim a rule — each valuation curve,
 *   each risk curve, the position: the scalers of a fired decision).
 * - "__ADHOC__<json>__<human-readable>" — REMOVED with the ad-hoc trim
 *   module (2026-12-12); kept parsing for history rows whose stored
 *   reasons carry the old prefix.
 *
 * Binary mode (no prefix) is returned as-is.
 *
 * The upstream builder is AlgoSignalCollector.build_signal_reason
 * (strategy/factors_and_algos/).
 */

export interface MixContribution {
  a: string;     // abbreviation (bb/macd/ma)
  algo: string;  // full algo name
  w: number;     // weight (0-1)
  c: number;     // raw signal_confidence (signed, -100..100)
  n: number;     // net contribution = w * c (signed)
}

/** The three CONTINUOUS kernels — the rule KINDS every dim rides under
 *  (dense daily series that only SCALE a fired decision: never fire one,
 *  never cancel one, never flip a side). The registry of dims and the
 *  family type live in kernelDims.ts. */
export type { ContinuousKernelName } from "@/shared/components/kernel-weights/kernelDims";
import {
  isParamsRecord,
  parseKernel,
} from "@/shared/components/kernel-weights/kernels";

export interface KernelEvidence {
  state: string;   // inactive | gate | amplify | nullify
  gate: number;    // the raw gate score (the weighted today signal)
  hist: number;    // the raw history score (the descriptor tensor applied to the lagged readings)
  amplify: number; // the configured amplification factor
  /** The HISTORY kernel's cell evidence — present only when the blend
   *  read a history: one entry per (lag day, descriptor) cell that
   *  carries weight (Python build_signal_reason → kernel_data["pot"]; a
   *  6-tuple since the descriptor tensor, 2026-12-15, a 5-tuple on the
   *  day matrix's rows — it reads `total`). */
  pot?: HistoryCellEvidence[];
  /** The CONTINUOUS DIMS' evidence (2026-12-14, every dim a rule) — one
   *  explicit entry per LIVE dim, present only when the blend ran its
   *  continuous stage (Python build_signal_reason →
   *  kernel_data["continuous"]). */
  continuous?: ContinuousKernelEvidence[];
  /** The factor ACTUALLY applied to this decision's confidence
   *  (kernel_data["scale"]: after the gate-control clamp kept the fired
   *  decision inside [threshold, 100] on its side) — the evidence's own
   *  key since the per-dim entries; 1 + (±tilt) while the blend wrote no
   *  such column. */
  scale?: number;
  /** The continuous kernels' FORMER combined face (kernel_data["today"])
   *  — what a row recorded before the per-dim entries carries. */
  today?: TodayEvidence;
}

/** A pot row since the descriptor tensor:
 *  `[lag, desc, buy_reading, w_buy, sell_reading, w_sell]`. */
type TensorPotRow = [
  lag: number,
  /** The descriptor the cell reads — any / count / total / mean / max. */
  desc: string,
  buy: number | null,
  buyWeight: number,
  sell: number | null,
  sellWeight: number,
];

/** A pot row recorded on the day-potential matrix:
 *  `[lag, buy_pot, w_buy, sell_pot, w_sell]` — it reads `total`. */
type MatrixPotRow = [
  lag: number,
  buy: number | null,
  buyWeight: number,
  sell: number | null,
  sellWeight: number,
];

/** One history cell's readings on a decision — Python
 *  AlgoSignalCollector.build_signal_reason → kernel_data["pot"] rows. */
export type HistoryCellEvidence = TensorPotRow | MatrixPotRow;

/** One history cell's readings, read positionally (the tuple labels
 *  only document the JSON row). */
export interface HistoryReading {
  /** The lag day (the readings are taken at t − lag). */
  lag: number;
  /** The descriptor the cell reads. */
  desc: string;
  /** That day's BUY reading (0..100 — what it measures is the
   *  descriptor's: a fired flag, a signal count, a confidence); null =
   *  no reading on the bar. */
  buy: number | null;
  /** The history's weight on the cell's BUY reading. */
  buyWeight: number;
  /** That day's SELL reading (0..100); null = no reading. */
  sell: number | null;
  /** The history's weight on the cell's SELL reading. */
  sellWeight: number;
}

function isTensorPotRow(p: HistoryCellEvidence): p is TensorPotRow {
  return p.length === 6;
}

/** A stored pot row in reading form. */
export function historyReadingOf(p: HistoryCellEvidence): HistoryReading {
  if (isTensorPotRow(p)) {
    const [lag, desc, buy, buyWeight, sell, sellWeight] = p;
    return { lag, desc, buy, buyWeight, sell, sellWeight };
  }
  const [lag, buy, buyWeight, sell, sellWeight] = p;
  return { lag, desc: "total", buy, buyWeight, sell, sellWeight };
}

/** One continuous DIM's evidence on a decision (Python
 *  AlgoSignalCollector.build_signal_reason → kernel_data["continuous"]):
 *  the dim's registry name (kernelDims.ts), its reading, its weight and
 *  the tilt it added. */
export interface ContinuousKernelEvidence {
  /** The dim's registry name — "valuation.pe",
   *  "risk.roof_floor_gap.slope_60d", "position" (the three family names
   *  valuation / risk / position on a row recorded before every dim
   *  became a rule). */
  name: string;
  /** The dim's reading at today, −1 … +1 (a valuation dim: +1 cheapest;
   *  a risk dim: +1 the curve's risk end; position: +1 fullest). Null =
   *  no reading (the position dim on a bar it did not fire). */
  score: number | null;
  /** The dim's weight (0 = inert). */
  weight: number;
  /** The tilt this dim ADDED to the decision — a valuation dim +w·score,
   *  a risk dim −w·score; the position dim its LIGHT side only:
   *  w × min(score, 0) since 2026-12-15 (a book at or above the middle
   *  of its range adds 0 — a row recorded before that date carries the
   *  former two-sided rule's −w·score). Positive favours holding (a
   *  bigger BUY, a smaller SELL). Null = no reading. */
  tilt: number | null;
}

/** One decision's continuous-kernel readings — the FORMER combined face
 *  (Python: AlgoSignalCollector.build_signal_reason →
 *  kernel_data["today"]), carried by rows recorded before the explicit
 *  per-kernel entries. */
export interface TodayEvidence {
  val: number;          // valuation score: −1 dear … +1 cheap (0 = no reading)
  risk: number;         // risk score: −1 low … +1 high (0 = no reading)
  pos: number | null;   // position level: −1 empty … +1 full (null = the
                        // position kernel is inert)
  tilt: number;         // the weighted tilt Σ (positive favours the BUY side)
  scale: number;        // the factor ACTUALLY applied to this decision's
                        // confidence (kernel_scale: after the gate-control
                        // clamp kept it within [threshold, 100] on its side)
}

const signed2 = (v: number): string => `${v >= 0 ? "+" : ""}${v.toFixed(2)}`;

/** The continuous kernels' FORMER combined face — "val +0.40 · risk -0.20
 *  · pos -0.50 → tilt +0.32 · ×1.32" (a row recorded before the explicit
 *  per-kernel entries). A zero reading (no curve value carried to the
 *  day) and the position level when its kernel is inert stay out. */
export function fmtTodayEvidence(t: TodayEvidence): string {
  const parts: string[] = [];
  if (t.val !== 0) parts.push(`val ${signed2(t.val)}`);
  if (t.risk !== 0) parts.push(`risk ${signed2(t.risk)}`);
  if (t.pos !== null && t.pos !== undefined) parts.push(`pos ${signed2(t.pos)}`);
  parts.push(`→ tilt ${signed2(t.tilt)} · ×${t.scale.toFixed(2)}`);
  return parts.join(" · ");
}

/** One continuous dim's READING — "+0.42 · w 1 → tilt +0.42" without
 *  its name (a keyed row labels itself). A dim without a reading says so:
 *  an inert one (weight 0) adds nothing, a live one shows no tilt. */
export function fmtContinuousReading(e: ContinuousKernelEvidence): string {
  const score = e.score === null ? "no reading" : signed2(e.score);
  const tilt = e.tilt === null
    ? (e.weight > 1e-9 ? "—" : "+0.00")
    : signed2(e.tilt);
  return `${score} · w ${fmtDimWeight(e.weight)} → tilt ${tilt}`;
}

/** One continuous dim's evidence — "valuation.pe +0.42 · w 1 → tilt
 *  +0.42" (a dim the registry does not know shows its raw name). */
export function fmtContinuousKernel(e: ContinuousKernelEvidence): string {
  return `${e.name} ${fmtContinuousReading(e)}`;
}

/** A dim weight without trailing zeros ("2", "0.5", "0.75", "1.25"). */
export function fmtDimWeight(w: number): string {
  return String(Number(w.toFixed(2)));
}

/** The continuous kernels' TOTAL tilt on a decision — the sum of the
 *  explicit entries' tilts (positive favours holding: a bigger BUY, a
 *  smaller SELL); 0 when the evidence carries no entry. */
export function continuousTiltOf(kernel: KernelEvidence): number {
  return (kernel.continuous ?? []).reduce((a, e) => a + (e.tilt ?? 0), 0);
}

/** One history cell's readings — "t-1[b 23.4 ×1 · s 4.1 ×0.5]" for a
 *  total-confidence cell (the face a day-matrix row always had),
 *  "t-8:max[s 91.7 ×2]" for another descriptor: that lag day's BUY and
 *  SELL reading under the history's weight on each (the Python reason's
 *  own `pot` grammar); a side that carries no weight stays out. */
export function fmtHistoryReading(r: HistoryReading): string {
  const fmt = (v: number | null): string => (v === null ? "–" : v.toFixed(1));
  const sides: string[] = [];
  if (r.buyWeight > 1e-9) sides.push(`b ${fmt(r.buy)} ×${fmtWeight(r.buyWeight)}`);
  if (r.sellWeight > 1e-9) sides.push(`s ${fmt(r.sell)} ×${fmtWeight(r.sellWeight)}`);
  const name = r.desc === "total" ? `t-${r.lag}` : `t-${r.lag}:${r.desc}`;
  return `${name}[${sides.join(" · ")}]`;
}

/** A stored pot row's face (fmtHistoryReading). */
export function fmtHistoryCell(p: HistoryCellEvidence): string {
  return fmtHistoryReading(historyReadingOf(p));
}

/** The history cells grouped by the descriptor they read, descriptors in
 *  first-seen order (the Python reason writes its cells by lag day, then
 *  registry order), a group's cells by lag day — one line per descriptor
 *  for a tooltip, however many cells the kernel carries. */
export function groupHistoryReadings(
  pot: readonly HistoryCellEvidence[] | undefined,
): { desc: string; readings: HistoryReading[] }[] {
  const groups: { desc: string; readings: HistoryReading[] }[] = [];
  for (const p of pot ?? []) {
    const r = historyReadingOf(p);
    const group = groups.find((g) => g.desc === r.desc);
    if (group) group.readings.push(r);
    else groups.push({ desc: r.desc, readings: [r] });
  }
  for (const g of groups) g.readings.sort((a, b) => a.lag - b.lag);
  return groups;
}

/** A kernel weight without trailing zeros ("1", "0.5", "1.14"). */
function fmtWeight(w: number): string {
  return String(Number(w.toFixed(2)));
}

export interface MixData {
  algos: MixContribution[];
  blended: number;          // sum of contributions = blended signal
  netted: boolean;          // some algos BUY, some SELL on the same bar
  side: string;             // BUY or SELL (the netted side)
  kernel?: KernelEvidence;  // the kernel comb's decision state (absent on
                            // the disabled-kernel fallback + old rows)
}

export interface AdhocData {
  k: string;    // action kind ("trim")
  lots: number; // position size at plan time (total_qty / 100)
  cap: number;  // the profit-aware cap that was breached (lots)
  pnl: number;  // mark-to-market standing (total_pnl / capital_deployed)
  r5: number;   // trailing small-rise return that armed the trim
  sell: number; // planned sell fraction (0-1)
}

const MIX_PREFIX = "__MIX__";
const ADHOC_PREFIX = "__ADHOC__";

/** Split "<prefix><json>__<human>" into the raw JSON string + human tail. */
function splitPrefixed(reason: string, prefix: string): {
  jsonStr: string;
  human: string;
} | null {
  const rest = reason.slice(prefix.length);
  const endIdx = rest.indexOf("__");
  if (endIdx < 0) {
    return null;
  }
  return { jsonStr: rest.slice(0, endIdx), human: rest.slice(endIdx + 2) };
}

export function parseMixReason(reason: string | null | undefined): {
  mix: MixData | null;
  adhoc: AdhocData | null;
  human: string;
} {
  if (!reason) {
    return { mix: null, adhoc: null, human: reason ?? "" };
  }
  if (reason.startsWith(MIX_PREFIX)) {
    const split = splitPrefixed(reason, MIX_PREFIX);
    if (!split) {
      return { mix: null, adhoc: null, human: reason };
    }
    try {
      const mix = JSON.parse(split.jsonStr) as MixData;
      return { mix, adhoc: null, human: split.human };
    } catch {
      return { mix: null, adhoc: null, human: split.human };
    }
  }
  if (reason.startsWith(ADHOC_PREFIX)) {
    const split = splitPrefixed(reason, ADHOC_PREFIX);
    if (!split) {
      return { mix: null, adhoc: null, human: reason };
    }
    try {
      const adhoc = JSON.parse(split.jsonStr) as AdhocData;
      return { mix: null, adhoc, human: split.human };
    } catch {
      return { mix: null, adhoc: null, human: split.human };
    }
  }
  return { mix: null, adhoc: null, human: reason };
}

/** Strip the __MIX__ / __ADHOC__ JSON payload, keeping the human-readable tail. */
export function stripMixPrefix(reason: string | null | undefined): string {
  return parseMixReason(reason).human;
}

// ---------------------------------------------------------------------------
//  The run's EXACT kernel config — what a decision tooltip's trigger
//  imports (user-directed 2026-12-17: "importing the exact config trigger
//  to tooltip, not to custom by rows")
// ---------------------------------------------------------------------------

/** The displayed run's exact kernel config as a decision tooltip's
 *  trigger reads it: the gate's dim → weight map (verbatim from the
 *  trained payload) and the config's own confidence threshold. A missing
 *  kernel block means the NEUTRAL gate — the caller treats an empty map
 *  as every family ×1. */
export interface ExactKernelConfig {
  gate: Record<string, number>;
  confThreshold: number | null;
}

/** Extract the exact kernel config from a run's stored params
 *  (StrategyBacktestResponse.params: the `kernel` block + the trading
 *  keys incl. `conf_threshold`). */
export function exactKernelOf(
  params: Record<string, unknown> | null | undefined,
): ExactKernelConfig {
  const kernel = parseKernel(isParamsRecord(params) ? params.kernel : null);
  const threshold = isParamsRecord(params) ? params.conf_threshold : null;
  return {
    gate: kernel ? { ...kernel.gate } : {},
    confThreshold:
      typeof threshold === "number" && Number.isFinite(threshold)
        ? threshold
        : null,
  };
}

/** The run's FT stress of one decision — what the singleton-signal
 *  tooltip's FT section renders and `ftStressColors` grades.
 *  `baselineConfidence` is the row's DISPLAYED confidence (the
 *  DecisionTable's derivation: a BUY's model confidence / qty, a SELL's
 *  qty / total_qty_before). */
export interface FtStress {
  /** The run's fault-tolerance percent (the label's N). */
  tolerance: number;
  /** The stressed confidence when OHLC moved up / down (0 = the trade
   *  would be REMOVED under that stress). */
  up: number;
  down: number;
  baselineConfidence: number;
}

/** The FT stress grades of one decision — per-direction % change vs the
 *  baseline confidence (guarded against div-by-zero; negative = cut),
 *  the per-direction color (dark red = signal disappeared, red > 60 %
 *  cut, amber > 30 % cut) and the CELL DOT color (the worst direction:
 *  dark red any gone > red > amber > gray). Shared by the FT section's
 *  rows and the DecisionTable's dot affordance. */
export function ftStressColors(stress: FtStress): {
  pctUp: number;
  pctDown: number;
  upGone: boolean;
  downGone: boolean;
  anyGone: boolean;
  upColor: string | undefined;
  downColor: string | undefined;
  dotColor: string;
} {
  const denom = stress.baselineConfidence > 0 ? stress.baselineConfidence : 1;
  const pctUp = (stress.up - stress.baselineConfidence) / denom * 100;
  const pctDown = (stress.down - stress.baselineConfidence) / denom * 100;
  const upGone = stress.up === 0;
  const downGone = stress.down === 0;
  const anyGone = upGone || downGone;
  const worstPct = Math.min(pctUp, pctDown);
  const dirColor = (gone: boolean, pct: number): string | undefined => {
    if (gone) return "#8b0000";
    if (pct <= -60) return "#f44336";
    if (pct <= -30) return "#ed6c02";
    return undefined;
  };
  return {
    pctUp,
    pctDown,
    upGone,
    downGone,
    anyGone,
    upColor: dirColor(upGone, pctUp),
    downColor: dirColor(downGone, pctDown),
    dotColor: anyGone
      ? "#8b0000"
      : worstPct <= -60
        ? "#f44336"
        : worstPct <= -30
          ? "#ed6c02"
          : "#9e9e9e",
  };
}

/**
 * Split one decision reason's human text into the tooltip's SUB-ROWS —
 * along the shared reason grammar's own markers, never a blind character
 * wrap:
 *
 *  • trailing `[scale …]` / `[amp …]` bracket disclosures (the oracle's
 *    confidence-scaling / amplification notes) peel off the end, one row
 *    each, brackets stripped;
 *  • the body splits at the depth-0 ` — ` / ` -> ` segment markers — the
 *    phrasing convention of the oracle (`_oracle/algo.py`) and the
 *    analysis-source / macd reason builders — paren-aware, so the
 *    oracle's grading parenthetical stays with its conf clause;
 *  • a segment whose tail is a LONG parenthetical (>= 25 chars, the lead
 *    ending in a word character — `conf 12.2/100 (the oracle's …)`,
 *    `ADHOC TRIM: sell 46% … (lots …)`) breaks it onto its own row; a
 *    short or mid-string group (`swing unknown (frontier pivot)`, the
 *    LAST DAY SELL math) stays inline.
 *
 * A reason carrying none of the markers comes back as ONE row — the
 * caller renders it unchanged (the mix/forecast/LDS voices stay compact).
 */
export function splitReasonRows(reason: string): string[] {
  const notes: string[] = [];
  let body = reason.trim();
  // Trailing bracket notes ([scale …] / [amp …]) — peel from the end.
  for (;;) {
    const m = /(?:^| )\[[^[\]]+\]$/.exec(body);
    if (!m) break;
    notes.unshift(m[0].trim().slice(1, -1));
    body = body.slice(0, m.index).trim();
  }
  // Depth-0 split on the " — " / " -> " segment markers.
  const segs: string[] = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < body.length; ) {
    const ch = body[i];
    if (ch === "(") {
      depth += 1;
      i += 1;
    } else if (ch === ")") {
      depth = Math.max(0, depth - 1);
      i += 1;
    } else if (
      depth === 0
      && (body.startsWith(" — ", i) || body.startsWith(" -> ", i))
    ) {
      const seg = body.slice(start, i).trim();
      if (seg) segs.push(seg);
      i += 3;
      start = i;
    } else {
      i += 1;
    }
  }
  const tail = body.slice(start).trim();
  if (tail) segs.push(tail);
  // A segment ending in a long parenthetical breaks it onto its own row.
  const rows: string[] = [];
  for (const seg of segs) {
    const m = /^(.+?[A-Za-z0-9%]) \(([^()]{25,})\)$/.exec(seg);
    if (m) {
      rows.push(m[1], `(${m[2]})`);
    } else {
      rows.push(seg);
    }
  }
  if (rows.length === 0) return [...notes];
  return [...rows, ...notes];
}
