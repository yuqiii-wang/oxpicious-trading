/**
 * oracleModel — the Oracle mode's MODEL vocabulary and readers: the UI
 * mirror of strategy/factors_and_algos/_oracle/config.py (the oracle's
 * model config) and of its trainer's grade (_oracle/train/evaluate.py
 * OracleGrade). Pure data + readers — no components.
 *
 * THE MODEL (2026-12-15, user-directed "fix oracle buy/sell confidence so
 * that its PNL and returns are much higher"): the oracle replays its
 * hindsight pivots as a COMPOUNDING SWING ACCOUNT — an account that starts
 * at the page's own start cash (100); each swing (a run of BUY pivots up to
 * the next SELL pivot) is ALL-IN of the whole current wealth at its
 * lowest-priced BUY pivot and ALL-OUT at its sell pivot; a swing whose
 * realized outcome after the fills and the fee is net-negative is not
 * taken; the open frontier swing is taken (unknown is not small). No
 * borrowing — the Annualized card is then the account's true CAGR. The
 * former default — the stored grade replayed as fixed lots — stays
 * loadable as sizing "units".
 *
 * THE TRAINER is the oracle's own (`_oracle.train`, never the kernel
 * trainer): every model of the closed space is replayed once for the
 * HIGHEST PNL / RETURN — the median per-code annualized return of the
 * model's account, the summed account PNL as the tiebreak — under one
 * guard, no code's account drawing down more than 25% of its peak wealth.
 * Its runs are told apart by `statics.method === "exhaustive"` plus the
 * era stamp `statics.params_version` — the earlier oracle trainer
 * (2026-12-14, the 192-point grade-curve grid under Calmar) stamped the
 * same method tag and stays a Calmar record (isEarlierOracleRun).
 */
import type {
  CalmarBundle,
  GateBlock,
  TrainConfigRow,
  TrainInfoResponse,
  TrainRunRow,
} from "@/lib/api-client";
import { fmtNum, fmtPct } from "@/shared/components/kernel-weights/kernels";

export const ORACLE_ALGO = "oracle";

/** The oracle trainer's `statics.method` tag (the kernel trainer stamps
 *  "hierarchical"). The EARLIER oracle trainer (2026-12-14 — the 192-point
 *  fixed-lot grade-curve grid graded by Calmar) stamped the same tag;
 *  `statics.params_version` (written since the swing account) and the
 *  bundles' reading tell the two eras apart. */
export const ORACLE_TRAINER_METHOD = "exhaustive";

/** The oracle model's params version a swing-account trainer run stamps
 *  in its ledger header (Python config.ORACLE_PARAMS_VERSION). */
export const ORACLE_PARAMS_VERSION = 2;

/** The oracle trainer's hard rule: no code's account draws down more than
 *  this fraction of its peak wealth. */
export const ORACLE_DD_LIMIT = 0.25;

export type OracleSizing = "units" | "wealth";
export type OracleEntry = "first" | "lowest";
export type OracleSwings = "all" | "positive";

export interface OracleModel {
  sizing: OracleSizing;
  entry: OracleEntry;
  swings: OracleSwings;
  /** The fixed-lot grade curve's knobs (ConfidenceScaleCfg) — read only
   *  by the `units` + `all` model (the replay until 2026-12-15). */
  scale: Readonly<Record<string, unknown>>;
}

/** What an untrained oracle runs — the compounding account at its
 *  production settings. */
export const ORACLE_DEFAULT_MODEL: Readonly<OracleModel> = {
  sizing: "wealth",
  entry: "lowest",
  swings: "positive",
  scale: {},
};

const SIZINGS: readonly OracleSizing[] = ["units", "wealth"];
const ENTRIES: readonly OracleEntry[] = ["first", "lowest"];
const SWINGS: readonly OracleSwings[] = ["all", "positive"];

function pick<T extends string>(v: unknown, allowed: readonly T[], fallback: T): T {
  return typeof v === "string" && (allowed as readonly string[]).includes(v) ? (v as T) : fallback;
}

function recordOf(v: unknown): Record<string, unknown> {
  return v !== null && typeof v === "object" && !Array.isArray(v) ? (v as Record<string, unknown>) : {};
}

/** A knob the way Python's `%g` prints it ("1", "0.5", "2"); null when
 *  the cell carries no number. */
function knob(v: unknown): string | null {
  return typeof v === "number" && Number.isFinite(v) ? String(v) : null;
}

/** The fixed-lot grade curve's knobs in one line — Python's
 *  ConfidenceScaleCfg.knobs(): the power, the floor, the frontier replay
 *  size and the exit mode, the side overrides included when set. */
export function oracleScaleKnobs(scale: Readonly<Record<string, unknown>> | null | undefined): string {
  const s = scale ?? {};
  const parts: string[] = [`p=${knob(s.grade_power) ?? "1"}`];
  for (const [key, tag] of [["buy_power", "bp"], ["sell_power", "sp"]] as const) {
    const v = knob(s[key]);
    if (v !== null) parts.push(`${tag}=${v}`);
  }
  parts.push(`floor=${knob(s.grade_floor) ?? "0"}`);
  for (const [key, tag] of [["buy_floor", "bf"], ["sell_floor", "sf"]] as const) {
    const v = knob(s[key]);
    if (v !== null) parts.push(`${tag}=${v}`);
  }
  parts.push(`null=${knob(s.null_conf) ?? "100"} exit=${typeof s.exit_mode === "string" ? s.exit_mode : "swing"}`);
  return parts.join(" ");
}

/** The oracle model a payload names — a trainer ledger's "kernel" cell (the
 *  oracle's model block: source / sizing / entry / swings / scale) or a
 *  config row's params (the trained `oracle_model` block, else the flat
 *  keys). A payload with no oracle key at all reads as null. A JSON string
 *  is tolerated (a JSONB cell). Values outside the vocabulary fall back the
 *  way Python's tolerant load does. */
export function readOracleModel(payload: unknown): OracleModel | null {
  if (payload === null || payload === undefined) return null;
  let raw: unknown = payload;
  if (typeof raw === "string") {
    try {
      raw = JSON.parse(raw);
    } catch {
      return null;
    }
  }
  if (raw === null || typeof raw !== "object" || Array.isArray(raw)) return null;
  const obj = raw as Record<string, unknown>;
  // A trained row names its block (`oracle_model`; a JSONB cell may arrive
  // as the JSON string). No block — or one that is not an object, which
  // Python's tolerant load also falls through from — reads the payload's
  // own flat keys.
  let block: unknown = obj.oracle_model;
  if (typeof block === "string") {
    try {
      block = JSON.parse(block);
    } catch {
      block = null;
    }
  }
  const hasBlock = block !== undefined && block !== null && typeof block === "object" && !Array.isArray(block);
  const src = hasBlock ? (block as Record<string, unknown>) : obj;
  const namesOracle =
    "sizing" in src || "entry" in src || "swings" in src || block !== undefined;
  if (!namesOracle) return null;
  return {
    sizing: pick(src.sizing, SIZINGS, ORACLE_DEFAULT_MODEL.sizing),
    entry: pick(src.entry, ENTRIES, ORACLE_DEFAULT_MODEL.entry),
    swings: pick(src.swings, SWINGS, ORACLE_DEFAULT_MODEL.swings),
    scale: recordOf(src.scale),
  };
}

/** True when the model IS the production default (a trainer never stores
 *  it as a trained row). */
export function isDefaultModel(m: OracleModel | null): boolean {
  return !!m
    && m.sizing === ORACLE_DEFAULT_MODEL.sizing
    && m.entry === ORACLE_DEFAULT_MODEL.entry
    && m.swings === ORACLE_DEFAULT_MODEL.swings;
}

/** The ORACLE's untrained default config payload — what the oracle key
 *  runs before anything is stored for it (Python
 *  OracleModelConfig.default_params(): the default model's flat keys
 *  beside two documentation-only constants, never read by code) — on the
 *  reserved wide default range, the way the DEFAULT card reads a stored
 *  row. */
export const ORACLE_DEFAULT_CONFIG_ROW: TrainConfigRow = {
  start_date: "1900-01-01",
  end_date: "9999-12-31",
  updated_at: null,
  params: {
    signal_source: "analysis.oracle_signals",
    confidence_ref:
      "the compounding swing account: each swing (a run of BUY pivots up to the next SELL pivot of analysis.oracle_signals) "
      + "is ALL-IN of the whole current wealth at its lowest-priced BUY pivot and ALL-OUT at its sell pivot, at the engine's "
      + "worst-case fills; a swing whose realized outcome after the fee is net-negative is not taken; the open frontier swing "
      + "(no sell pivot yet) is taken — unknown is not small. sizing=units replays the stored favorable-move grade as fixed lots instead",
    sizing: ORACLE_DEFAULT_MODEL.sizing,
    entry: ORACLE_DEFAULT_MODEL.entry,
    swings: ORACLE_DEFAULT_MODEL.swings,
  },
};

/** The oracle key's ACTIVE model and where it comes from — the latest
 *  trained row's (a model the gate shipped), else the stored default
 *  row's (the loader merges a stored row over the code default, so a row
 *  that predates a key inherits the default for it), else the code
 *  default. */
export function activeOracleModel(
  data: TrainInfoResponse | null,
): { model: OracleModel; source: "trained" | "default"; note: string } {
  const trained = data?.trained[0] ?? null;
  const trainedModel = readOracleModel(trained?.params);
  if (trained && trainedModel) {
    return {
      model: trainedModel,
      source: "trained",
      note: `the latest trained row (${trained.start_date ?? "?"}) — shipped by the oracle trainer's gate`,
    };
  }
  const storedModel = readOracleModel(data?.default?.params);
  const stale = !!data?.default && !storedModel;
  return {
    model: storedModel ?? { ...ORACLE_DEFAULT_MODEL },
    source: "default",
    note: data?.default
      ? stale
        ? "the stored default row predates the swing account — its missing keys inherit the code default"
        : "the stored default row (the algo's DEFAULT_PARAMS)"
      : "nothing stored for this key yet — the code default (OracleModelConfig.DEFAULT_ORACLE_MODEL)",
  };
}

/** The oracle replay's PINS — fixed execution facts every model replays
 *  at, never searched: the fee / slippage constants
 *  (strategy/_trading/constants.py), the holding gate the runner pins at
 *  1 for the oracle (strategy/factors_and_algos/_algo/base.py — a pivot
 *  exit is never blocked) and the fault tolerance the page pins. */
export const ORACLE_REPLAY_ROWS: ReadonlyArray<{ label: string; meaning: string }> = [
  {
    label: "fee",
    meaning: "0.2% of the BUY notional (deducted from the cash) — no fee on a sell",
  },
  {
    label: "fills",
    meaning: "worst-case: a BUY at max(high, close + 5% × range), a SELL at min(low, close − 5% × range) — the oracle never fills better than the worst print of its bar",
  },
  {
    label: "holding gate",
    meaning: "1 bar — the oracle's pivot exit is never blocked by the strategy's holding gate",
  },
  {
    label: "fault tolerance",
    meaning: "the page's pinned 10% — the OHLC stress re-decides each pivot; the account's model confidence is read under it",
  },
];

function isOracleTrainerRun(run: TrainRunRow | null | undefined): boolean {
  return run?.statics?.method === ORACLE_TRAINER_METHOD;
}

/** True for a training run the SWING-ACCOUNT oracle trainer recorded
 *  (since 2026-12-15): its ledger header stamps the oracle model's params
 *  version; a header without the stamp is read off its bundle — the
 *  account's reading is on it. The earlier trainer's 2026-12-14 run (the
 *  192-point fixed-lot grade-curve grid under Calmar) carries the same
 *  method tag and is NOT one of these. */
export function isOracleRun(run: TrainRunRow | null | undefined): boolean {
  if (!isOracleTrainerRun(run)) return false;
  const version = run.statics?.params_version;
  if (typeof version === "number") return version >= ORACLE_PARAMS_VERSION;
  return run.search_metrics?.annualized !== undefined;
}

/** True for a run the EARLIER oracle trainer recorded (2026-12-14: the
 *  192-point fixed-lot grade-curve grid graded by Calmar) — kept as
 *  history; it renders its Calmar record, never the account's reading. */
export function isEarlierOracleRun(run: TrainRunRow | null | undefined): boolean {
  return isOracleTrainerRun(run) && !isOracleRun(run);
}

/** True for a config row that replays one of the oracle's SWING models —
 *  whose engine confidence is a quantity (the account) or a full lot, so a
 *  BUY's qty is not its confidence. */
export function isSwingModelRow(row: TrainConfigRow | null | undefined): boolean {
  const m = readOracleModel(row?.params);
  return !!m && (m.sizing === "wealth" || m.swings === "positive");
}

/** The model's knobs in one line — Python's `OracleModelConfig.knobs()`:
 *  the account's three decisions, the positive lots, or the grade curve. */
export function oracleKnobs(m: OracleModel | null): string {
  if (!m) return "n/a";
  if (m.sizing === "wealth") return `wealth entry=${m.entry} swings=${m.swings}`;
  if (m.swings === "positive") return "units swings=positive";
  return `units ${oracleScaleKnobs(m.scale)}`;
}

/** One trainer trial's model in one line (its "kernel" cell is the oracle
 *  model block). */
export function oracleTrialKnobs(kernel: unknown): string {
  return oracleKnobs(readOracleModel(kernel));
}

/** The model in words. */
export function oracleModelLabel(m: OracleModel | null): string {
  if (!m) return "n/a";
  if (m.sizing === "wealth") {
    return `compounding account · ${m.entry === "lowest" ? "lowest-priced" : "first"} pivot · `
      + (m.swings === "positive" ? "positive swings" : "every swing");
  }
  return m.swings === "positive"
    ? "fixed lots · positive swings"
    : `fixed lots · the grade curve (${oracleScaleKnobs(m.scale)}) — the replay until 2026-12-15`;
}

/** A bundle's standing against the oracle trainer's guard. */
export function oracleRuleText(b: CalmarBundle | null | undefined): string {
  if (!b) return "n/a";
  if (b.no_trades) return "no trades";
  return b.constraint_ok
    ? `within the ${fmtPct(ORACLE_DD_LIMIT, 0)} guard`
    : `over the ${fmtPct(ORACLE_DD_LIMIT, 0)} guard (${fmtPct(b.max_dd_pct)})`;
}

/** A trainer run's grid spend — its report's `grid` block (the closed
 *  space's size and how many replays ran vs were reused); null on a run
 *  recorded without it. */
export interface OracleGridSpend {
  size: number | null;
  replaysComputed: number | null;
  replaysReused: number | null;
}

export function oracleGridSpend(run: TrainRunRow | null | undefined): OracleGridSpend | null {
  const grid = run?.report?.grid;
  if (!grid || typeof grid !== "object") return null;
  const g = grid as Record<string, unknown>;
  const count = (v: unknown): number | null =>
    typeof v === "number" && Number.isFinite(v) ? v : null;
  return {
    size: count(g.size) ?? run?.space_size ?? null,
    replaysComputed: count(g.replays_computed),
    replaysReused: count(g.replays_reused),
  };
}

/** The grid's axes in words — the closed space the trainer replayed (the
 *  run's own `statics.grid` record; the known vocabulary before any run). */
export function oracleGridAxes(run: TrainRunRow | null | undefined): string {
  const recorded = run?.statics?.grid;
  const axes: string[] = [];
  if (recorded && typeof recorded === "object") {
    for (const [name, axis] of Object.entries(recorded as Record<string, unknown>)) {
      if (Array.isArray(axis)) {
        axes.push(`${name} ${(axis as unknown[]).map((v) => (typeof v === "number" ? String(v) : String(v))).join(" / ")}`);
      }
    }
  }
  return axes.length > 0 ? axes.join(" × ") : "";
}

/** The three decisions of the active model, as key-value rows. */
export function oracleModelRows(m: OracleModel | null): Array<{ label: string; meaning: string }> {
  if (!m) return [];
  return [
    {
      label: "sizing",
      meaning: m.sizing === "wealth"
        ? "wealth — the compounding account: each swing is all-in of the whole current wealth, all-out at its sell pivot; no borrowing. The Annualized card is the account's true CAGR."
        : "units — fixed lots: a BUY buys its stored grade as units, a SELL exits the grade fraction of the book (the replay until 2026-12-15).",
    },
    {
      label: "entry",
      meaning: m.sizing !== "wealth"
        ? "— (fixed lots take every BUY pivot)"
        : m.entry === "lowest"
          ? "lowest — the account waits in cash for the run's lowest-priced BUY pivot (hindsight), then goes all-in."
          : "first — the account goes all-in at the run's first BUY pivot.",
    },
    {
      label: "swings",
      meaning: m.swings === "positive"
        ? "positive — a swing whose realized outcome after the fills and the fee is net-negative is not taken; the open frontier swing is taken (unknown is not small)."
        : "all — every swing is taken.",
    },
  ];
}

/** A grade bundle on one line — the oracle's reading (the page's own). */
export function oracleGradeLine(b: CalmarBundle | null | undefined): string {
  if (!b) return "n/a";
  const ann = b.annualized !== undefined ? fmtPct(b.annualized) : "n/a";
  const pnl = b.account_pnl !== undefined ? fmtNum(b.account_pnl, 1) : fmtNum(b.pnl, 1);
  return `annualized ${ann} · account PNL ${pnl} · worst DD ${fmtPct(b.max_dd_pct)}`
    + ` · ${b.n_trades} exits`;
}

/** The gate's verdict in words for an oracle run. */
export function oracleGateVerdict(
  run: TrainRunRow | null,
  gate: GateBlock | null,
): string {
  if (!run) return "not run yet for this config";
  if (run.status === "running") return "running…";
  if (run.winner_trial_no === 0) {
    return "The production default won the grid — nothing to ship (the default is what an untrained oracle runs).";
  }
  if (!gate) {
    return "The test span was switched off (--test-frac 0, study mode) — the grid's winner ships ungated.";
  }
  return gate.passed
    ? "The grid's winner beat the production default on the untouched test span — its model is upserted as the trained config."
    : "The grid's winner did not beat the production default on the untouched test span — nothing is written; the oracle keeps the default.";
}

/** The model section's "what is this" popover (the Model Configs dialog). */
export const ORACLE_MODEL_INFO = {
  title: "The oracle's model — a compounding swing account",
  description:
    "The Oracle mode replays the hindsight pivots of analysis.oracle_signals (BUY at a local minimum, SELL at a local maximum; one per side per 5-day window) " +
    "through the same trading engine every strategy runs on — so its PNL and its annualized return depend on HOW BIG each pivot's action is. " +
    "Until 2026-12-15 a pivot's size was its stored favorable-move grade in fixed lots (a median 56 units a BUY, a median 56% of the book a SELL) on a ~1x book that never " +
    "re-deployed its profits — the account grew by a few hundred on the start cash 100 while the signal portfolios' books ran 3-19x, which is why the oracle's " +
    "annualized return read LOW beside them.\n" +
    "THE MODEL NOW: an account starting at the page's start cash (100); each swing — a run of BUY pivots up to the next SELL pivot — is ALL-IN of the whole current " +
    "wealth at its lowest-priced BUY pivot and ALL-OUT at its sell pivot, at the engine's worst-case fills; the profit compounds swing over swing, nothing is borrowed, " +
    "so the Annualized card is the account's true CAGR. A swing whose realized outcome after the fills and the fee is net-negative is not taken (13-46% of the swings " +
    "lose under the worst-case fills — a pivot optimal in hindsight is not a guaranteed win at the worst print of its bar); the open frontier swing is taken (unknown is not small).\n" +
    "THE TRAINER is the oracle's own (`_oracle.train` — never the kernel trainer, never the signal families): the pivots and their grades are static, so nothing is learned; " +
    "every model of the closed space is replayed once for the HIGHEST PNL / return the page shows (the median per-code annualized return of its account, the summed account PNL " +
    "as the tiebreak) under one guard — no code's account draws down more than 25% of its peak wealth — then graded on the test span and shipped only on a strict win over " +
    "the production default. Perfect foresight: a reference, not a tradable signal.",
} as const;

/** What the oracle trainer's four steps do (the step tiles' popovers). */
export const ORACLE_STEP_INFO = {
  baselines: {
    description:
      "The PRODUCTION DEFAULT model is graded first on the training span — the compounding swing account: an account starting at the page's start cash (100), " +
      "each swing (a run of BUY pivots up to the next SELL pivot) all-in of the whole current wealth at its lowest-priced pivot and all-out at its sell pivot, " +
      "the swings that lose after the fills and the fee not taken. It is the point every candidate must beat.\n" +
      "A model is scored by the PNL / return the page shows — the median per-code annualized return of its account (end equity on the start cash, compounded over the span), " +
      "the summed account PNL as the tiebreak — under the guard that no code's account draws down more than 25% of its peak wealth. One deterministic replay per model, same fetched pivots, same engine.",
  },
  sweep: {
    description:
      "Every other model of the oracle's CLOSED confidence space is replayed once on the same training span — nothing is learned, the pivots and their grades are static: " +
      "the account's variants (which BUY pivot takes the all-in × which swings are taken), the positive fixed lots (100 units on the BUY pivots whose own swing nets positive), " +
      "and the 192-point fixed-lot grade curve (the replay until 2026-12-15). A model whose mapping reproduces an already-replayed confidence column reuses that replay. " +
      "The lowest loss wins; ties keep the earlier trial, so the default keeps its seat.",
  },
  grade: {
    description:
      "The grid's winner is graded ONCE on the test span — the last part of each code's history the grid never read — by the same PNL / return reading; " +
      "the official risk score is the tiebreak. Hard rule: no code's account may draw down more than 25% of its peak wealth.",
  },
  shipGate: {
    description:
      "The winner and the production default are graded once more on the untouched test span. The winner ships only on a strict win (loss, then account PNL, then official risk); " +
      "a tie, a loss, or the default itself winning the grid writes nothing — the oracle keeps the default. The point rule alone decides a ship (no bootstrap: the inputs are hindsight labels). " +
      "The finished training's final result is a real oracle run through the code trend with the active model.",
  },
} as const;
