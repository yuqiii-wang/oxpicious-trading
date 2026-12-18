import { fetchJson } from "./_cache";
import { HttpError } from "./_retry";
import type {
  StrategySecType,
  RunHistoryResponse,
  StrategyBacktestResponse,
  StrategyRiskResponse,
} from "@shared/types";

// Re-exported for the api-client barrel (the run-history selector's types).
export type { RunHistoryResponse } from "@shared/types";
import type { RunHistoryItem } from "@shared/types";
export type { RunHistoryItem };

// ---------------------------------------------------------------------------
//  Strategy — singleton backtest
//  TTL-only cache (ephemeral backtest, no DB write).
//
//  Signal selection (signals-picked-up era, 2026-11-07): the user picks a
//  SET of analysis signal families as TAGS — NO weights (weighting was
//  removed, user-directed). The families are DATA-DRIVEN from the
//  analysis tier (analysis_signals.history_signals events; see
//  fetchSignalFamilies).
//
//  - Single family: strategy_name = the family name (e.g. "macd").
//  - Multiple families: strategy_name = "portfolio:macd+mov_rsi" (equal
//    blend; built by selectionToStrategyName, mirrors the Python
//    portfolio_name in strategy/factors_and_algos/portfolio.py).
//
//  The resolved strategy_name drives the DATA load (backtest/risks
//  SQL-filter on strategy_name). The Run button passes the SERIALIZED
//  selection ("macd,mov_rsi") to Python's --algo arg.
//
//  Default: ["macd"].
// ---------------------------------------------------------------------------

/** The signal-family selection: family names, NO weights. */
export type StrategySelection = string[];

/** Default selection: MACD only. User can add families from there. */
export const DEFAULT_STRATEGY_SELECTION: StrategySelection = ["macd"];

/** Fault tolerance pinned to 10% (2026-11-17, user-directed) — mirrors
 *  DEFAULT_FAULT_TOLERANCE in strategy/_trading/constants.py and the API
 *  service default. No UI control varies it. */
export const DEFAULT_FAULT_TOLERANCE = 10;

/** Build the _ft{N} suffix for a fault tolerance percentage (0-20).
 *  0 → "" (no suffix); 10 → "_ft10". Mirrors Python append_ft_suffix(). */
export function ftSuffix(ft: number): string {
  if (!ft || ft <= 0) return "";
  return `_ft${Math.round(ft)}`;
}

/** Build the strategy_name from a family selection (mirrors Python
 *  portfolio_name() in strategy/factors_and_algos/portfolio.py).
 *  - Single family: returns the family name (e.g. "macd").
 *  - Multiple families: returns "portfolio:macd+mov_rsi" (equal blend,
 *    names sorted for stability — no weights).
 *  - Empty: returns "" (invalid — caller should guard).
 *  When ft > 0, appends _ft{N} suffix (e.g. "macd_ft10") so the FT variant
 *  is a distinct strategy in the DB. */
export function selectionToStrategyName(
  selection: StrategySelection,
  ft: number = 0,
): string {
  const active = [...new Set(selection)].sort();
  if (active.length === 0) return "";
  const base = active.length === 1 ? active[0] : `portfolio:${active.join("+")}`;
  return base + ftSuffix(ft);
}

/** Serialize a selection for the Python --algo CLI arg.
 *  Format: "macd,mov_rsi" (family names only — no weights). */
export function serializeSelection(selection: StrategySelection): string {
  return [...new Set(selection)].sort().join(",");
}

/** Build a short label for the selection (for running alerts).
 *  "macd" or "macd + mov_rsi". Appends " FT{N}%" when FT is enabled. */
export function selectionLabel(
  selection: StrategySelection,
  ft: number = 0,
): string {
  const active = [...new Set(selection)].sort();
  if (active.length === 0) return "No signal family";
  const base = active.join(" + ");
  return ft && ft > 0 ? `${base} · FT${Math.round(ft)}%` : base;
}

// ---------------------------------------------------------------------------
//  Signal family tags (GET /api/strategy/singleton/signal-families)
// ---------------------------------------------------------------------------

/** One selectable signal family: name + evidence footprint. */
export interface SignalFamilyInfo {
  /** The family label — also the Python algo name + single-run
   *  strategy_name (e.g. "macd", "mov_rsi"). */
  name: string;
  /** Recorded standalone-tier events for this sec_type. */
  n_events: number;
  /** Distinct codes with events. */
  n_codes: number;
  /** Newest event date (the data horizon). */
  latest_date: string | null;
}

/** Fetch the selectable signal families for a sec_type — the analysis
 *  families with recorded standalone-tier events (the tag menu options;
 *  data-driven from the analysis signals tier). */
export function fetchSignalFamilies(
  secType: StrategySecType,
): Promise<SignalFamilyInfo[]> {
  return fetchJson<{ sec_type: string; families: SignalFamilyInfo[] }>(
    `/api/strategy/singleton/signal-families?sec_type=${secType}`,
  ).then((j) => j.families ?? []);
}

export function fetchSingletonBacktest(
  code: string,
  secType: StrategySecType,
  selection: StrategySelection = DEFAULT_STRATEGY_SELECTION,
  ft: number = 0,
  /** When given, load THIS run (the run-history selector) instead of the
   *  latest/active one. */
  seqId: number | null = null,
): Promise<StrategyBacktestResponse> {
  const strategyName = selectionToStrategyName(selection, ft);
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  params.set("strategy_name", strategyName);
  if (seqId != null) params.set("seq_id", String(seqId));
  const qs = params.toString();
  return fetchJson<StrategyBacktestResponse>(
    `/api/strategy/singleton/backtest${qs ? `?${qs}` : ""}`,
  );
}

export function fetchSingletonRisks(
  code: string,
  secType: StrategySecType,
  selection: StrategySelection = DEFAULT_STRATEGY_SELECTION,
  ft: number = 0,
  /** When given, load THIS run's risks (the run-history selector). */
  seqId: number | null = null,
): Promise<StrategyRiskResponse> {
  const strategyName = selectionToStrategyName(selection, ft);
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  params.set("strategy_name", strategyName);
  if (seqId != null) params.set("seq_id", String(seqId));
  const qs = params.toString();
  return fetchJson<StrategyRiskResponse>(
    `/api/strategy/singleton/risks${qs ? `?${qs}` : ""}`,
  );
}

// ---------------------------------------------------------------------------
//  By-run fetchers — the Portfolio tab's list rows know the EXACT
//  strategy_name + seq_id of the run they mirror (arbitrary names like
//  "portfolio:bollinger+ma_cross_ft10" or "ma_spread_trading" are not
//  expressible as a selection+ft pair), so these take the raw name.
// ---------------------------------------------------------------------------

/** The singleton backtest of ONE recorded run (raw strategy_name). */
export function fetchSingletonBacktestByRun(
  code: string,
  secType: StrategySecType,
  strategyName: string,
  seqId: number,
): Promise<StrategyBacktestResponse> {
  const params = new URLSearchParams({
    code, sec_type: secType, strategy_name: strategyName,
    seq_id: String(seqId),
  });
  return fetchJson<StrategyBacktestResponse>(
    `/api/strategy/singleton/backtest?${params.toString()}`);
}

/** The risks of ONE recorded run (raw strategy_name). */
export function fetchSingletonRisksByRun(
  code: string,
  secType: StrategySecType,
  strategyName: string,
  seqId: number,
): Promise<StrategyRiskResponse> {
  const params = new URLSearchParams({
    code, sec_type: secType, strategy_name: strategyName,
    seq_id: String(seqId),
  });
  return fetchJson<StrategyRiskResponse>(
    `/api/strategy/singleton/risks?${params.toString()}`);
}

/** Fetch the run history for a selection — recent strategy_identity runs
 *  (newest first), each with its stored params config. Feeds the run
 *  selector; pair a picked run's seq_id with fetchSingletonBacktest /
 *  fetchSingletonRisks to display it. */
export function fetchSingletonRunHistory(
  code: string,
  secType: StrategySecType,
  selection: StrategySelection = DEFAULT_STRATEGY_SELECTION,
  ft: number = 0,
): Promise<RunHistoryResponse> {
  const strategyName = selectionToStrategyName(selection, ft);
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  params.set("strategy_name", strategyName);
  const qs = params.toString();
  return fetchJson<RunHistoryResponse>(
    `/api/strategy/singleton/run-history${qs ? `?${qs}` : ""}`,
  );
}

/** Result of POST /api/strategy/singleton/run|train — the SUBMIT receipt
 *  (2026-11-18 async submit; the request resolves at the cluster accept,
 *  not when the process exits). The job's outcome travels through
 *  fetchStrategyProcessStatus / fetchStrategyProcessResult under the
 *  same process-id-tag. */
export interface RunStrategyResult {
  /** True when the cluster accepted the job (it may still fail later). */
  accepted: boolean;
  /** True when NO process was spawned because one with the SAME
   *  process-id-tag is already running (dedupe path). */
  already_running: boolean;
  /** The spawned child's pid (null while unknown / deduped). */
  pid?: number | null;
  /** The process-id-tag the run was registered under. */
  process_id_tag?: string;
  /** The verbatim failure reason when accepted is false (cluster
   *  rejection text or the unreachable-area operator message). */
  error?: string;
}

/** Build the process-id-tag for a Run Strategy invocation. Must match the
 *  server-side default (singleton-run:<sec_type>:<code>:<algo>:<ft>) so
 *  UI-passed and server-default tags dedupe identically.
 *  The selection joins with "+" (NOT the comma serialization): the
 *  cluster's tag charset forbids commas (jobs.py TAG_RE) and the
 *  process-status query splits its tag list ON commas — a comma tag
 *  would be rejected by the cluster AND self-fragment in the status
 *  poll. py-runner's clusterSafeTag converges the server-side default
 *  tag to this same string. */
export function singletonRunTag(
  code: string,
  secType: StrategySecType,
  selection: StrategySelection = DEFAULT_STRATEGY_SELECTION,
  ft: number = 0,
): string {
  return `singleton-run:${secType}:${code}:${[...new Set(selection)].sort().join("+")}:${ft}`;
}

/** Build the process-id-tag for a Train Model invocation (must match the
 *  server-side default singleton-train:<sec_type>:<code>:<algo>). The
 *  selection joins with "+" (clusterSafeTag converts the server-side
 *  comma serialization to the same form — the cluster tag charset
 *  forbids commas). */
export function singletonTrainTag(
  code: string,
  secType: StrategySecType,
  selection: StrategySelection = DEFAULT_STRATEGY_SELECTION,
): string {
  const active = [...new Set(selection)].sort();
  if (active.length === 0) active.push(...DEFAULT_STRATEGY_SELECTION);
  return `singleton-train:${secType}:${code}:${active.join("+")}`;
}

/** One strategy process tag's ENRICHED registry entry — the cluster's
 *  snake_case status payload (running / known / pid / started_at /
 *  ended_at / exit_code / adopted; epoch seconds; exit_code null =
 *  unfinished or unknowable, e.g. a run adopted after a cluster
 *  restart). */
export interface StrategyProcessStatus {
  running: boolean;
  known: boolean;
  pid: number | null;
  started_at: number | null;
  ended_at: number | null;
  exit_code: number | null;
  adopted: boolean;
}

/** Running-state of strategy process tags — polled on mount and on an
 *  adaptive cadence (60s idle, faster while a REMOTE process runs), so a
 *  page refresh puts the Run/Train buttons back into their spinning
 *  state and the exit edge (with exit_code) reloads data / surfaces the
 *  failure tail. */
export async function fetchStrategyProcessStatus(
  tags: ReadonlyArray<string>,
): Promise<Record<string, StrategyProcessStatus>> {
  const params = new URLSearchParams();
  if (tags.length) params.set("process_id_tag", tags.join(","));
  const res = await fetch(
    `/api/strategy/singleton/process-status?${params.toString()}`,
  );
  if (!res.ok) {
    throw new HttpError(res.status, await res.text());
  }
  const json = (await res.json()) as {
    status: Record<string, StrategyProcessStatus>;
  };
  return json.status ?? {};
}

/** One submitted job's outcome + log tail (the cluster's /jobs/result
 *  payload). known=false for an unknown or LRU-evicted tag. The strategy
 *  page fetches this when the status poll sees a job exit with a
 *  non-zero exit code, to surface the process's own stderr tail. */
export interface StrategyProcessResult {
  known: boolean;
  running: boolean;
  exit_code: number | null;
  stdout: string;
  stderr: string;
}

export async function fetchStrategyProcessResult(
  tag: string,
): Promise<StrategyProcessResult> {
  const params = new URLSearchParams();
  params.set("process_id_tag", tag);
  const res = await fetch(
    `/api/strategy/singleton/process-result?${params.toString()}`,
  );
  if (!res.ok) {
    throw new HttpError(res.status, await res.text());
  }
  const json = (await res.json()) as { result: StrategyProcessResult };
  return json.result;
}

/** Result of GET /api/strategy/singleton/check. */
export interface CheckExistingResult {
  exists: boolean;
  seq_id?: number;
  seq_no?: number;
  start_date?: string;
  end_date?: string | null;
  scenario?: string | null;
  status?: string;
  fault_tolerance?: number | null;
  /** The code's latest analysis row date (mov_ave_spreads_detail —
   *  the same horizon the strategy runner trims to). Null when the
   *  code has no analysis rows. */
  analysis_latest_date?: string | null;
  /** True when the run's end_date ends before the code's analysis
   *  horizon — the run is stale (a rerun extends it); Run Strategy
   *  force-reruns it directly, without the PK confirmation modal. */
  stale?: boolean | null;
}

/**
 * Check if a strategy_identity row already exists for the current
 * (code, secType, selection, ft). Returns the existing row metadata if
 * found, or { exists: false } if no run exists yet.
 */
export async function checkExistingStrategy(
  code: string,
  secType: StrategySecType,
  selection: StrategySelection = DEFAULT_STRATEGY_SELECTION,
  ft: number = 0,
): Promise<CheckExistingResult> {
  const strategyName = selectionToStrategyName(selection, ft);
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  params.set("strategy_name", strategyName);
  const qs = params.toString();
  const res = await fetch(
    `/api/strategy/singleton/check${qs ? `?${qs}` : ""}`,
  );
  if (!res.ok) {
    throw new HttpError(res.status, await res.text());
  }
  return (await res.json()) as CheckExistingResult;
}

/**
 * Submit the singleton backtest + risk computation for one (code,
 * secType) via the backend. Returns at the cluster ACCEPT — the process
 * keeps running server-side; poll fetchStrategyProcessStatus under the
 * same process-id-tag for the running state (NOT cached — always a
 * fresh POST).
 *
 * The selection is serialized as "macd,mov_rsi" (family names, no
 * weights) and passed to Python's --algo arg.
 *
 * When `force` is true (default), passes --force to Python so existing
 * rows are deleted and replaced. When false, the Python script skips
 * already-existing rows.
 */
export async function runSingletonStrategy(
  code: string,
  secType: StrategySecType,
  selection: StrategySelection = DEFAULT_STRATEGY_SELECTION,
  ft: number = 0,
  force: boolean = true,
  processIdTag?: string,
): Promise<RunStrategyResult> {
  const serialized = serializeSelection(selection);
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  params.set("algo", serialized);
  if (ft && ft > 0) params.set("fault_tolerance", String(ft));
  if (!force) params.set("force", "false");
  if (processIdTag) params.set("process_id_tag", processIdTag);
  const qs = params.toString();
  const res = await fetch(
    `/api/strategy/singleton/run${qs ? `?${qs}` : ""}`,
    { method: "POST" },
  );
  if (!res.ok) {
    const text = await res.text();
    throw new HttpError(res.status, text);
  }
  return (await res.json()) as RunStrategyResult;
}

/**
 * Train Model — submit the kernel trainer
 * (`python -m strategy.factors_and_algos._kernel.train`) for one
 * (code, secType) via the backend; on a train-gate PASS it upserts the
 * winning convolution kernels into strategy.algo_configs (the NEXT Run
 * Strategy uses them automatically; on a gate fail the neutral kernel —
 * the equal blend — stays). Returns at the cluster ACCEPT — training runs
 * minutes server-side; poll fetchStrategyProcessStatus under the same
 * process-id-tag. Training writes no backtest rows itself, so there is
 * no PK conflict path.
 */
export async function trainStrategyModel(
  code: string,
  secType: StrategySecType,
  selection: StrategySelection = DEFAULT_STRATEGY_SELECTION,
  processIdTag?: string,
): Promise<RunStrategyResult> {
  const serialized = serializeSelection(selection);
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  params.set("algo", serialized);
  if (processIdTag) params.set("process_id_tag", processIdTag);
  const qs = params.toString();
  const res = await fetch(
    `/api/strategy/singleton/train${qs ? `?${qs}` : ""}`,
    { method: "POST" },
  );
  if (!res.ok) {
    const text = await res.text();
    throw new HttpError(res.status, text);
  }
  return (await res.json()) as RunStrategyResult;
}

// ---------------------------------------------------------------------------
//  Train Model history (GET /api/strategy/singleton/train-info)
// ---------------------------------------------------------------------------

/** One algo_configs row: default (is_default) or trained. */
export interface TrainConfigRow {
  start_date: string | null;
  end_date: string | null;
  params: Record<string, unknown>;
  updated_at: string | null;
}

/** The history kernel's DESCRIPTORS (v12, 2026-12-15; Python
 *  _kernel.data_definitions.HISTORY_DESCRIPTORS) — what one lag day's
 *  per-side READING measures over the accumulated families' signals on
 *  that bar (the custom rules are never accumulated):
 *    any   — did the side fire that day (100 / 0)
 *    count — the fired families' gate weight, % of the gate total
 *    total — the fired families' gate-weighted confidence, % of the gate
 *            total (the former day potential)
 *    mean  — the fired signals' gate-weighted average confidence
 *    max   — the strongest single fired signal's confidence */
export const HISTORY_DESCRIPTOR_NAMES = ["any", "count", "total", "mean", "max"] as const;

export type HistoryDescriptorName = (typeof HISTORY_DESCRIPTOR_NAMES)[number];

/** The descriptors the TRAINER sweeps (Python
 *  _kernel.data_definitions.SEARCHED_HISTORY_DESCRIPTORS) — count /
 *  total / max since 2026-12-15. `any` / `mean` stay in the registry
 *  above: a row trained before the narrowing names them and reads as
 *  recorded; they get no search coordinate. */
export const SEARCHED_HISTORY_DESCRIPTOR_NAMES = ["count", "total", "max"] as const;

/** The descriptor a history row without `desc` reads (Python
 *  DEFAULT_HISTORY_DESCRIPTOR) — every row recorded before v12. */
export const DEFAULT_HISTORY_DESCRIPTOR: HistoryDescriptorName = "total";

/** One cell row of the history kernel's DESCRIPTOR TENSOR (v10 named the
 *  lag day's two weights; v12, 2026-12-15, added the descriptor): the
 *  reading the row scales is the one at lag `t − lag` of descriptor
 *  `desc` (absent = "total"); `buy` scales its BUY reading, `sell` its
 *  SELL reading. Both 0 = the cell is out of the history (never stored). */
export interface HistoryDayRow {
  lag: number;
  buy: number;
  sell: number;
  desc?: HistoryDescriptorName;
}

/** A history row recorded BEFORE 2026-12-14 — a weight per
 *  (lag, family). Python projects it onto the day matrix (buy = sell =
 *  the row's mean family weight; config._legacy_day) until the kernel is
 *  retrained; the UI reader projects it the same way. */
export interface LegacyHistoryRow {
  lag: number;
  weights: Record<string, number>;
}

export type KernelHistoryRow = HistoryDayRow | LegacyHistoryRow;

/** The CONVOLUTION KERNELS — the strategy's one trained param
 *  (Python: strategy.factors_and_algos._kernel.config.KernelParams).
 *  Two KINDS of kernel read two kinds of input:
 *
 *  EVENT kernels — over the signals' sparse events; the only ACTION
 *  sources. One GATE kernel (a weight per family at t — the custom
 *  rules + the Short-Term Movs families) whose score Σ g_f·sig_f[t]
 *  alone fires a decision; and the HISTORY kernel, the descriptor tensor
 *  (v12: cells t-1..t-10 × the descriptors any / count / total / mean /
 *  max × buy / sell; v10: the 5 × 2 day-potential matrix, its `total`
 *  cells): an agreeing history amplifies a fired gate (conf = clip(gate
 *  + amplify·hist)), a disagreeing gate nullifies the history. An EMPTY
 *  gate map is the naive gate (every
 *  family 1.0 — the equal-weight blend); an EMPTY history is OFF — the
 *  NEUTRAL kernel, the production default.
 *
 *  CONTINUOUS kernels — over dense daily series (2026-12-13): valuation,
 *  risk and position SCALE a fired decision's confidence, reading today
 *  only (a cheap valuation, a low risk and a light position encourage the
 *  BUY and discourage the SELL, the opposite states the other way;
 *  conf × (1 ± tilt) — a tilt never flips a side). EVERY DIM IS A RULE
 *  (v11, 2026-12-14): one `continuous` row per dim — each valuation
 *  curve, each risk curve, the position — with its own weight (0 =
 *  INERT). A TRAINED kernel's payload lists every dim its study probed;
 *  the NEUTRAL kernel serializes without the key. A payload recorded
 *  before v11 carries the three family blocks (`valuation` / `risk` /
 *  `position`) instead — Python projects them onto the dim their codes
 *  named; the UI reader (kernelDims.ts) projects the same way. */
export interface KernelPayload {
  gate: Record<string, number>;
  /** The history kernel: cell rows since v10 (each naming its descriptor
   *  since v12; absent = total), legacy per-family rows on runs recorded
   *  before 2026-12-14. */
  history: ReadonlyArray<KernelHistoryRow>;
  amplify: number;
  /** EVERY DIM IS A RULE (v11): one row per continuous dim, inert or
   *  live, in registry order; absent on a neutral or a pre-v11 payload. */
  continuous?: ReadonlyArray<ContinuousDimRow>;
  /** The position dim's rolling reference window in bars (the production
   *  default 252) — present on a trained v11 payload. */
  position_window?: number;
  /** v8–v10: the valuation family's single block (projected onto a dim by
   *  the readers). Absent = inert. */
  valuation?: ValuationKernelBlock;
  /** v8–v10: the risk family's single block. Absent = inert. */
  risk?: RiskKernelBlock;
  /** v8–v10: the position family's block. Absent = inert. */
  position?: PositionKernelBlock;
}

/** One continuous dim of a v11 kernel (Python config.ContinuousDimCfg):
 *  the registry name (`valuation.pe`, `risk.roof_floor_gap.slope_60d`,
 *  `position`) and the dim's weight (0 = inert). */
export interface ContinuousDimRow {
  name: string;
  weight: number;
}

/** Base of a continuous kernel's block: its kernel weight (0 = inert). */
interface ContinuousKernelBlockBase {
  weight: number;
}

export interface ValuationKernelBlock extends ContinuousKernelBlockBase {
  /** The curve read (label_dim valuation_type); null = the scope's default
   *  (index / etf / stock: PE; debt: the policy-bank spread). */
  valuation_type?: number | null;
}

export interface RiskKernelBlock extends ContinuousKernelBlockBase {
  /** The curve read (label_dim risk_type / risk_sub_type); null = the
   *  scope's default (roof_floor_gap · range_position_252d). */
  risk_type?: number | null;
  risk_sub_type?: number | null;
}

export interface PositionKernelBlock extends ContinuousKernelBlockBase {
  /** The rolling reference window in bars (the production default 252). */
  window?: number | null;
}

/** A SIGNAL's gate weight vocabulary (v11, 2026-12-14, user-directed —
 *  _kernel.data_definitions.SIGNAL_WEIGHT_LEVELS): the custom rules and
 *  the Short-Term Movs families each weigh within these nine steps. */
export const SIGNAL_WEIGHT_LEVELS = [0, 0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2] as const;

/** The closed vocabulary of the OTHER kernel weights — a history cell's
 *  buy / sell weight (each lag day × descriptor × side its own) and a
 *  continuous dim's weight (_kernel.data_definitions.KERNEL_WEIGHT_LEVELS)
 *  — the trainer's choices. */
export const KERNEL_WEIGHT_LEVELS = [0, 0.5, 1, 2] as const;

/** In-sample grade of one kernel candidate (train/loss.py
 *  CalmarLoss.evaluate + the cross-code totals evaluate.grade adds). */
export interface CalmarBundle {
  loss: number;
  calmar: number;
  n_trades: number;
  constraint_ok: boolean;
  no_trades: boolean;
  constraint_deficit: number;
  total_return: number;
  max_dd_pct: number;
  violation: boolean;
  risk_score: number | null;
  pnl: number;
  capital: number;
  max_dd_abs: number;
  dd_trough_date: string | null;
  n_decisions: number;
  /** The report-only ANNUALIZED faces (train/loss.py annualized_faces,
   *  2026-12-15; absent on bundles recorded before): ann_return = the
   *  strategy page's Annualized Return — the PnL compounded on the
   *  one-lot notional of 100; the engine has no capital budget (a BUY's
   *  qty is its confidence, every BUY restarts the holding clock), so
   *  this face grows with the book's stacking. ann_return_capital = the
   *  same PnL on the PEAK CAPITAL DEPLOYED — the scale-aware face the
   *  ship gate's bootstrap tests. n_days = the pooled span with a daily
   *  row. */
  ann_return?: number;
  ann_return_capital?: number;
  n_days?: number;
  per_code: Record<string, {
    pnl: number;
    capital: number;
    n_decisions: number;
    /** The oracle's per-code account reading (absent on kernel bundles). */
    annualized?: number;
    dd_pct?: number;
    account_pnl?: number;
  }>;
  /** The ORACLE trainer's reading (strategy/factors_and_algos/_oracle/
   *  train/evaluate.py OracleGrade — absent on every kernel-trainer
   *  bundle): the median per-code ANNUALIZED return of the model's
   *  account — the page's own reading (end equity on the assumed start
   *  cash 100, compounded over the run's span) and the trainer's
   *  objective — its mean / min / max across codes, and the summed
   *  account PNL (net of fees). On an oracle bundle the shared keys
   *  carry the account's meaning: total_return = the median per-code
   *  total return on the start cash, max_dd_pct = the WORST code's
   *  account drawdown (the 25% guard), calmar = annualized / that
   *  drawdown, n_trades = the exits. */
  annualized?: number;
  annualized_mean?: number;
  annualized_min?: number;
  annualized_max?: number;
  account_pnl?: number;
  /** The WALK-FORWARD's decay-weighted grade (train/walkforward.py
   *  WalkForwardEvaluator.weighted_grade — the run's gate bundles since
   *  2026-12-16; absent on every segment grade): weighted = each day's
   *  PnL weighed 2^(−age / half-life) from the latest bar;
   *  includes_training = the fold-0 lookback window (under the final
   *  kernel) graded beside the test blocks at their lightest weight. The DD and
   *  the return are the WEIGHTED path's, on the UNSCALED peak capital.
   *  SINCE the alpha/beta grading (2026-12-16, the same day): the
   *  bundle's loss / calmar grade the ALPHA PnL — the strategy's book
   *  less the market chords' (buy-and-hold per block — beta) — against
   *  the strategy's REAL weighted drawdown; the raw faces above keep
   *  their raw meaning beside them, and the alpha / beta faces below
   *  are absent on every bundle recorded before the refactor. */
  weighted?: boolean;
  includes_training?: boolean;
  /** The ALPHA/BETA faces (train/loss.py excess_faces — walk-forward
   *  grades and fold bundles since the alpha/beta grading; absent
   *  before): alpha_pnl = the strategy's PnL less the market chords'
   *  (the extra profit from trading the fluctuation — in a continuously
   *  falling block a flat book sits at the alpha ceiling +|gap| by pure
   *  avoidance), beta_pnl = the market chords' own PnL (what any holder
   *  gets for free); *_return on the peak capital deployed,
   *  *_ann_return_capital annualized. alpha_dd_pct / _abs / _trough_date
   *  = the ALPHA path's own drawdown (weighted_grade only). */
  alpha_pnl?: number;
  beta_pnl?: number;
  alpha_return?: number;
  beta_return?: number;
  alpha_ann_return_capital?: number;
  beta_ann_return_capital?: number;
  alpha_dd_pct?: number;
  alpha_dd_abs?: number;
  alpha_dd_trough_date?: string | null;
}

/** One fold of the WALK-FORWARD protocol (training_runs.report
 *  .walkforward.folds — train/__main__._fold_record): what the fold
 *  trained through (and, since 2026-12-17, the window's start date),
 *  the test block its kernel decides, its own search's
 *  spend, its training grade and what its kernel earned on the block it
 *  had not seen (the test book's level change — a flat start at the first
 *  boundary, one book through the latest bar with the kernel swapped
 *  every block). The last fold trains through the latest bar: it has no
 *  test block — its kernel is the one that would ship. */
export interface WalkForwardFold {
  fold: number;
  /** The fold's TRAINING WINDOW start — the earliest active code's
   *  lookback-window start on the union date axis (2026-12-17; absent
   *  on runs recorded before it). */
  train_start?: string | null;
  /** The last training date of the fold (the row before its block). */
  trained_through: string | null;
  test_start?: string | null;
  test_end?: string | null;
  n_evals: number;
  n_committed: number;
  /** Coordinates that moved against the previous fold's kernel (null on
   *  the burn-in fold). */
  kernel_changed: number | null;
  seconds?: number;
  train?: Pick<CalmarBundle, "loss" | "calmar" | "total_return" | "max_dd_pct" | "n_trades" | "n_days">
    & { ann_return?: number; ann_return_capital?: number;
        alpha_pnl?: number; alpha_ann_return_capital?: number };
  test_pnl?: number | null;
  /** The gate-only baseline's own PnL over the same block. */
  test_pnl_baseline?: number | null;
  /** The market chords' PnL over the block (beta — the underlying's
   *  buy-and-hold gap t+1..t+60; the alpha/beta grading, absent before). */
  test_beta?: number | null;
  /** test_pnl − test_beta: the extra profit from trading the
   *  fluctuation over the block (positive in a falling block = pure
   *  avoidance; its ceiling |test_beta| is the flat book). */
  test_alpha?: number | null;
  /** The test book's cumulative level at the block's end. */
  test_level?: number | null;
}

/** The walk-forward protocol's record (training_runs.report
 *  .walkforward — train/__main__._walk_grade; absent on runs recorded
 *  under the single-holdout split before 2026-12-16, and on a series too
 *  short for the walk). The gate's bundles (report.gate) are the
 *  decay-weighted grades; the bootstrap CI reads `test_segment`. */
export interface WalkForwardBlock {
  /** The protocol's parameters. Two eras: since 2026-12-16 (user-directed
   *  "only 4 future steps by a stride of 60d, a total of 240d, for the
   *  lookback implement a min of 5 years, then extend to a max 8 years,
   *  earlier than 8 years can just forget the data") — n_blocks test
   *  blocks anchored at the latest bar, each fold trained on the code's
   *  trailing lookback before its boundary (min / max lookback rows);
   *  the first cut of the same day — burnin_rows (the fixed 5-year
   *  burn-in) + min_is_rows, the fold trained on the expanding prefix. */
  cfg?: { n_blocks?: number; block_rows?: number; half_life_rows?: number | null;
    min_lookback_rows?: number; max_lookback_rows?: number;
    burnin_rows?: number; min_is_rows?: number; min_blocks?: number;
    grade_training?: boolean } | null;
  plan?: { n_folds?: number; block_rows?: number; test_span_rows?: number;
    min_lookback_rows?: number; max_lookback_rows?: number;
    burnin_rows?: number; first_test?: string | null; applicable?: boolean;
    test_starts?: (string | null)[]; test_ends?: (string | null)[] } | null;
  /** How the decay's total weight splits between the training window
   *  (the rows before the first boundary) and the test blocks. */
  weight_shares?: { training: number; test: number } | null;
  folds?: WalkForwardFold[] | null;
  /** The per-block ALPHA/BETA tallies (the alpha/beta grading; absent
   *  before): hit_rate = the share of blocks where the trading beat
   *  buy-and-hold, mean_alpha_up / mean_alpha_down split by the block's
   *  own direction (a falling block's alpha is the avoidance credit). */
  alpha?: { n_blocks: number; hit_rate: number | null;
    mean_alpha: number | null; mean_alpha_up: number | null;
    mean_alpha_down: number | null; worst_alpha: number | null;
    best_alpha: number | null; alpha_total: number | null;
    beta_total: number | null } | null;
  /** The stitched walk and the baseline on the test blocks alone (a flat
   *  start at the first boundary, unweighted — the former protocol's
   *  holdout semantics, the CI's basis). */
  test_segment?: { winner?: CalmarBundle | null; baseline?: CalmarBundle | null } | null;
  /** The decay-weighted grades on the test blocks alone (when the
   *  protocol's grade includes the training window). */
  grade_test_only?: { winner?: CalmarBundle | null; baseline?: CalmarBundle | null } | null;
  /** The incremental engine's tally: kernel-fold grades, dictionary
   *  hits, blends vs column reuses, extensions vs from-row-0 runs, the
   *  engine rows computed against a from-scratch recompute. */
  incremental?: Record<string, unknown> | null;
  n_evals_total?: number;
}

/** The train gate (train/__main__.py): the winner vs the gate-only
 *  baseline (the production default), both graded once on the untouched
 *  test span. ADVISORY since 2026-12-16 (user-directed "ship on every
 *  training"): the verdict is recorded evidence — every completed study
 *  ships the winner's kernels regardless (statics "ship": "on-complete"
 *  stamps the runs recorded since). */
export interface GateBlock {
  passed: boolean;
  winner: CalmarBundle | null;
  baseline: CalmarBundle | null;
  /** The gate's uncertainty bundle (train/bootstrap.py GateBootstrap,
   *  2026-12-12): paired block-bootstrap CIs on the candidate-vs-
   *  baseline differential (the stationary Δ annualized return's 95%
   *  CI — the verdict's evidence row). */
  uncertainty?: GateUncertainty | null;
}

/** One Δ metric's bootstrap summary (train/bootstrap.py): the actual
 *  sample's point estimate, the percentile CI and P(candidate better).
 *  Δ drawdown is inverted (negative Δ = the candidate drew down less). */
export interface DeltaCiRow {
  point: number | null;
  ci_low: number | null;
  ci_high: number | null;
  p_better: number | null;
  valid_frac: number | null;
}

/** The gate's block-bootstrap uncertainty bundle: per bootstrap flavor,
 *  one summary per Δ metric; `sensitivity` re-runs the stationary
 *  bootstrap at L=10/42 around the default L=21. */
export interface GateUncertainty {
  reps: number;
  block: number;
  level: number;
  seed: number;
  days: number;
  stationary: Record<string, DeltaCiRow>;
  moving_block: Record<string, DeltaCiRow>;
  sensitivity?: Record<string, Record<string, DeltaCiRow>> | null;
  seconds?: number | null;
  skipped_reason?: string;
}

/** Report-only diagnostics over the sweep's trial family
 *  (report.diagnostics, train/bootstrap.py TrialDiagnostics): CSCV
 *  Probability of Backtest Overfitting + the winner's Deflated Sharpe
 *  Ratio (DSR doubles as the multiple-testing-adjusted Sharpe) + the
 *  Bonferroni line on the gate's Δ p. Neither value changes a ship
 *  decision. */
export interface TrainDiagnostics {
  pbo?: { value?: number; n_trials?: number; n_combos?: number; s_blocks?: number; skipped?: string } | null;
  dsr?: {
    dsr?: number;
    sr_winner_daily?: number;
    sr_winner_annualized?: number;
    sr_benchmark_daily?: number;
    n_trials?: number;
    skew?: number;
    kurtosis?: number;
    days?: number;
    skipped?: string;
  } | null;
  bonferroni?: { p_raw?: number; p_adj?: number; n_trials?: number } | null;
  n_trials_axis?: number;
  note?: string;
}

/** Stage C's continuous-kernel verdict — the persisted report key is
 *  `today` (training_runs.report.stages.scaling.today; runs recorded
 *  2026-12-14 while the stage was an exhaustive 4^3 grid): the all-off
 *  point every valuation × risk × position combination was graded
 *  against, and the best combination the grid found — what the Model
 *  Configs dialog shows beside "inert". */
export interface TodayGridVerdict {
  n_points?: number;
  /** Continuous kernels carrying weight in the stage's winner. */
  n_live?: number;
  inert?: { trial_no: number; loss: number; calmar: number };
  best?: {
    trial_no: number;
    weights: Record<string, number>;
    loss: number;
    calmar: number;
  } | null;
  /** Set when no continuous kernel has source data on the study's frames. */
  skipped?: string;
}

/** Stage C's CONTINUOUS DIMS verdict since every dim is a rule (v11 —
 *  the persisted report key `continuous`,
 *  training_runs.report.stages.scaling.continuous): the dims the study
 *  had data for and their weight vocabulary, the dims sweep's spend, the
 *  all-inert point every dim move was graded against and the best move
 *  the sweep tried. */
export interface ContinuousDimsVerdict {
  skipped?: string;
  /** The dims that had source data on the study's frames. */
  dims?: string[];
  /** The dims' weight vocabulary. */
  levels?: number[];
  n_evals?: number;
  n_committed?: number;
  sweeps?: number;
  /** Dims carrying weight in the stage's winner. */
  n_live?: number;
  live?: Record<string, number>;
  inert?: { trial_no: number; loss: number; calmar: number } | null;
  best?: {
    trial_no: number;
    weights: Record<string, number>;
    loss: number;
    calmar: number;
  } | null;
}

/** One hierarchical stage's block (training_runs.report.stages, written
 *  by train/search.py): the stage's seed, spend, committed moves and its
 *  winning kernel at the training span. */
export interface TrainStageBlock {
  stage: number;
  title: string;
  seed: string;
  n_coordinates?: number;
  n_evals?: number;
  n_committed?: number;
  winner_trial_no?: number | null;
  search_loss?: number;
  kernel?: KernelPayload;
  skipped?: string;
  /** Stage C's amplification blocks and — on runs recorded while the
   *  stage was an exhaustive grid (2026-12-14) — the grid's levels
   *  (`today_kernels` / `today_points` are the persisted names of the
   *  three continuous kernels' coordinates). */
  grid?: {
    amplify_levels?: number[];
    today_kernels?: string[];
    today_points?: number;
    blocks?: { name: string; n_evals: number }[];
  } | null;
  today?: TodayGridVerdict | null;
  /** The dims verdict since every dim is a rule (v11). */
  continuous?: ContinuousDimsVerdict | null;
}

/** training_runs.report: the full-series report, the train gate and the
 *  hierarchical stages' blocks + the report-only diagnostics. */
export interface TrainReport {
  full_series?: {
    winner?: CalmarBundle | null;
    baseline?: CalmarBundle | null;
  } | null;
  gate?: GateBlock | null;
  /** The hierarchical stages' blocks: `gate` → `history` → `scaling`
   *  (Stage C since 2026-12-14, the amplification + continuous-kernel
   *  grid — always written, the ran block or its `skipped` reason).
   *  `amplify` → `today` are the two scaler stages of runs recorded
   *  2026-12-12..14, before they merged (`today` is absent on runs
   *  recorded before 2026-12-13). */
  stages?: {
    gate?: TrainStageBlock;
    history?: TrainStageBlock;
    amplify?: TrainStageBlock;
    today?: TrainStageBlock;
    scaling?: TrainStageBlock;
  } | null;
  diagnostics?: TrainDiagnostics | null;
  /** The TRAINING SPAN's dates under the split protocol (the training
   *  grade's first/last row across the codes — 2026-12-17; absent on
   *  walk-forward runs, whose folds carry each fold's own window). */
  train_span?: { start: string; end: string } | null;
  /** The ORACLE trainer's record (_oracle.train, a run whose
   *  `statics.method` is "exhaustive" — absent on every kernel-trainer
   *  run): the closed space it replayed and its spend — the grid's size
   *  and how many models ran an engine replay vs reused an identical
   *  confidence column's. */
  grid?: {
    size?: number;
    axes?: Record<string, unknown[]>;
    replays_computed?: number;
    replays_reused?: number;
  } | null;
  /** The ORACLE trainer's objective + method note in words. */
  objective?: string;
  note?: string;
  /** The WALK-FORWARD protocol's record (since 2026-12-16 — the default
   *  test protocol; a run under `--protocol split` carries null). */
  walkforward?: WalkForwardBlock | null;
}

/** One training_runs header (a Train Model invocation). */
export interface TrainRunRow {
  run_id: number;
  status: string;
  /** The evaluation budget (max_evals); n_trials is what actually ran. */
  trials: number;
  seed: number | null;
  test_frac: number;
  started_at: string | null;
  finished_at: string | null;
  winner_trial_no: number | null;
  /** The categorical kernel space the arrangement spans — null on runs
   *  recorded before the kernel trainer (2026-12-12). */
  space_size: number | null;
  best_params: Record<string, unknown> | null;
  /** The winning convolution kernels; null on pre-kernel runs (a legacy
   *  run carries its old matrix JSON here — renders as legacy). */
  winner_kernel: KernelPayload | null;
  search_metrics: CalmarBundle | null;
  test_metrics: CalmarBundle | null;
  error_text: string | null;
  report: TrainReport | null;
  /** The study inputs snapshot (arrangement, sweeps, max_evals, method
   *  + `stages`, the stage list the run executed since 2026-12-14)
   *  — "method: hierarchical" picks the Training Logs' staged strip;
   *  null on pre-staged runs. */
  statics: (Record<string, unknown> & { stages?: string[] }) | null;
  /** REAL count of the run's trial rows (one per evaluated kernel). */
  n_trials: number;
}

/** One evaluated kernel candidate (training_trials). */
export interface TrainTrialRow {
  run_id: number;
  trial_no: number;
  kernel: KernelPayload;
  search_metrics: CalmarBundle;
  search_loss: number;
  constraint_ok: boolean;
  no_trades: boolean;
  /** The hierarchical stage that evaluated the trial (label_dim
   *  training_stage: 0 baseline / 1 gate / 2 history / 5 scaling —
   *  3 amplify / 4 today on runs recorded before the scalers merged);
   *  null on pre-staged rows (the former flat sweep). */
  stage: number | null;
  stageLabel: string | null;
}

export interface TrainInfoResponse {
  default: TrainConfigRow | null;
  trained: TrainConfigRow[];
  runs: TrainRunRow[];
  trials: TrainTrialRow[];
  trials_run_id: number | null;
}

/**
 * Fetch the Train Model info bundle from the DB: the config key's default
 * row, the trained config rows, the training run headers, and the
 * evaluated kernels of the latest run — or of `runId` when given (the UI
 * run selector re-fetches on change).
 *
 * `strategyName` is the FT-LESS config key (the family name, or
 * "portfolio:…" for a mixed selection — `selectionToStrategyName(sel)`
 * WITHOUT the ft argument): algo_configs / training_runs are keyed
 * ft-less; the _ft{N} suffix is run identity only.
 *
 * NOT cached (plain fetch) — must be fresh right after a training run.
 */
export async function fetchTrainInfo(
  code: string,
  secType: StrategySecType,
  strategyName: string = selectionToStrategyName(DEFAULT_STRATEGY_SELECTION),
  runId: number | null = null,
): Promise<TrainInfoResponse> {
  const params = new URLSearchParams();
  if (code) params.set("code", code);
  if (secType) params.set("sec_type", secType);
  params.set("strategy_name", strategyName);
  if (runId !== null) params.set("run_id", String(runId));
  const qs = params.toString();
  const res = await fetch(
    `/api/strategy/singleton/train-info${qs ? `?${qs}` : ""}`,
  );
  if (!res.ok) {
    throw new HttpError(res.status, await res.text());
  }
  return (await res.json()) as TrainInfoResponse;
}

// ---------------------------------------------------------------------------
//  Forecast next day — the σ-ladder scenario register (Strategy → Forecast)
// ---------------------------------------------------------------------------

import type {
  ForecastNextDayResponse,
  ForecastNextDayRow,
} from "@shared/types";
export type { ForecastNextDayResponse, ForecastNextDayRow };

/** Build the process-id-tag for a Run Forecast invocation (must match
 *  the server-side default forecast-run:<sec_type> so UI-passed and
 *  server-default tags dedupe identically). */
export function forecastRunTag(secType: StrategySecType): string {
  return `forecast-run:${secType}`;
}

/** Fetch the forecast register (GET /api/strategy/forecast) — one
 *  code's σ ladder when `code` is given, else every code's LATEST
 *  anchor (the page's default all-codes view). `watchedOnly` = the
 *  Watch List Selected mode (only strategy.watch_list codes); every
 *  row carries the `watched` flag either way. Cached briefly — the
 *  rows only change on a Run Forecast / the nightly tier. */
export async function fetchForecast(
  secType: StrategySecType,
  code: string | null = null,
  anchorDate: string | null = null,
  watchedOnly: boolean | null = null,
): Promise<ForecastNextDayResponse> {
  const params = new URLSearchParams();
  if (secType) params.set("sec_type", secType);
  if (code) params.set("code", code);
  if (anchorDate) params.set("anchor_date", anchorDate);
  if (watchedOnly) params.set("watched_only", "true");
  const qs = params.toString();
  return fetchJson<ForecastNextDayResponse>(
    `/api/strategy/forecast${qs ? `?${qs}` : ""}`,
  );
}

/** Run Forecast — submit the forecast pipeline
 *  (`python -m strategy.forecast_next_day`) to the backend (it
 *  delegates to the cluster strategist). The module is incremental;
 *  resolves at the cluster ACCEPT — poll fetchStrategyProcessStatus
 *  under the forecast tag. `scope = "watch"` runs the user-curated
 *  watch list only (strategy.watch_list — the page's Selected watch
 *  mode); the default "all" is the full pass (index: every code; stock:
 *  curated important). Always a fresh POST (never cached). */
export async function runForecast(
  secType: StrategySecType,
  processIdTag?: string,
  scope: "all" | "watch" = "all",
): Promise<RunStrategyResult> {
  const params = new URLSearchParams();
  if (secType) params.set("sec_type", secType);
  if (scope === "watch") params.set("scope", "watch");
  if (processIdTag) params.set("process_id_tag", processIdTag);
  const qs = params.toString();
  const res = await fetch(
    `/api/strategy/forecast/run${qs ? `?${qs}` : ""}`,
    { method: "POST" },
  );
  if (!res.ok) {
    const text = await res.text();
    throw new HttpError(res.status, text);
  }
  return (await res.json()) as RunStrategyResult;
}

/** Curated important stock codes (importance_rank <= 1 in
 *  stats.sec_importance_ranks) — gates stock chips on Strategy pages. */
export function fetchStrategyImportantStocks(): Promise<string[]> {
  return fetchJson<{ codes: string[] }>(
    "/api/strategy/important-stocks",
  ).then((j) => j.codes ?? []);
}

/** Standard ChinaBond curve × tenor registry for Strategy Singleton & Forecast. */
export function fetchStrategyDebtTenors(): Promise<Record<string, string[]>> {
  return fetchJson<{ tenors_by_curve: Record<string, string[]> }>(
    "/api/strategy/debt-tenors",
  ).then((j) => j.tenors_by_curve ?? {});
}
