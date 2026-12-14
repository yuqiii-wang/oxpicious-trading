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

/** The CONVOLUTION KERNELS — the strategy's one trained param
 *  (Python: strategy.factors_and_algos._kernel.config.KernelParams).
 *  One GATE kernel (a weight per family at t) + FIVE HISTORY 1-D kernels
 *  (one per lag t-1..t-5, a weight per family) + the AMPLIFICATION factor.
 *  The gate score Σ g_f·sig_f[t] is the ONLY action source; an agreeing
 *  history amplifies the gate (conf = clip(gate + amplify·hist)), a
 *  disagreeing gate nullifies the history. An EMPTY gate map is the naive
 *  gate (every family 1.0 — the equal-weight blend); history kernels with
 *  no weights are OFF — the NEUTRAL kernel, the production default.
 *
 *  PLUS the THREE TODAY KERNELS (2026-12-13): confidence SCALERS that read
 *  today only — a cheap valuation, a low risk and a light position
 *  encourage the BUY and discourage the SELL, the opposite states the
 *  other way (conf × (1 ± tilt); a tilt never flips a side). Each carries
 *  a kernel weight (0 = INERT, the default). A kernel whose today kernels
 *  are all inert serializes WITHOUT the blocks (the unchanged v7 payload),
 *  so the three keys are optional on a stored payload. */
export interface KernelPayload {
  gate: Record<string, number>;
  history: ReadonlyArray<{ lag: number; weights: Record<string, number> }>;
  amplify: number;
  /** Valuation: scales by cheapness — the valuation curve's own-history
   *  percentile rank (analysis_signals.valuation.pct_rank); absent = inert. */
  valuation?: ValuationKernelBlock;
  /** Risk: scales by the risk curve's percentile rank; absent = inert. */
  risk?: RiskKernelBlock;
  /** Position: scales by the strategy's own rolling book (empty → full
   *  over the trailing `window` bars); absent = inert. */
  position?: PositionKernelBlock;
}

/** Base of a today kernel's block: its kernel weight (0 = inert). */
interface TodayKernelBlockBase {
  weight: number;
}

export interface ValuationKernelBlock extends TodayKernelBlockBase {
  /** The curve read (label_dim valuation_type); null = the scope's default
   *  (index / etf / stock: PE; debt: the policy-bank spread). */
  valuation_type?: number | null;
}

export interface RiskKernelBlock extends TodayKernelBlockBase {
  /** The curve read (label_dim risk_type / risk_sub_type); null = the
   *  scope's default (roof_floor_gap · range_position_252d). */
  risk_type?: number | null;
  risk_sub_type?: number | null;
}

export interface PositionKernelBlock extends TodayKernelBlockBase {
  /** The rolling reference window in bars (the production default 252). */
  window?: number | null;
}

/** The closed vocabulary of a kernel weight
 *  (_kernel.data_definitions.KERNEL_WEIGHT_LEVELS) — the trainer's
 *  choices. */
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
  per_code: Record<string, { pnl: number; capital: number; n_decisions: number }>;
}

/** The train gate (train/__main__.py): the winner vs the gate-only
 *  baseline (the production default), both graded once on the untouched
 *  OOS span. */
export interface GateBlock {
  passed: boolean;
  winner: CalmarBundle | null;
  baseline: CalmarBundle | null;
  /** The gate's uncertainty bundle (train/bootstrap.py GateBootstrap,
   *  2026-12-12): paired block-bootstrap CIs on the candidate-vs-
   *  baseline differential — the gate ships only when the stationary Δ
   *  annualized return's 95% CI lower bound sits above 0. */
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

/** One hierarchical stage's block (training_runs.report.stages, written
 *  by train/search.py): the stage's seed, spend, committed moves and its
 *  winning kernel at the in-sample span. */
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
}

/** training_runs.report: the full-series report, the train gate and the
 *  hierarchical stages' blocks + the report-only diagnostics. */
export interface TrainReport {
  full_series?: {
    winner?: CalmarBundle | null;
    baseline?: CalmarBundle | null;
  } | null;
  gate?: GateBlock | null;
  /** The hierarchical stages' blocks (Stage A gate → B history → C amplify
   *  → D today). `today` is absent on runs recorded before Stage D
   *  (2026-12-13); a run under the new trainer always writes it — the ran
   *  block, or one carrying its `skipped` reason. */
  stages?: {
    gate?: TrainStageBlock;
    history?: TrainStageBlock;
    amplify?: TrainStageBlock;
    today?: TrainStageBlock;
  } | null;
  diagnostics?: TrainDiagnostics | null;
}

/** One training_runs header (a Train Model invocation). */
export interface TrainRunRow {
  run_id: number;
  status: string;
  /** The evaluation budget (max_evals); n_trials is what actually ran. */
  trials: number;
  seed: number | null;
  oos_frac: number;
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
  oos_metrics: CalmarBundle | null;
  error_text: string | null;
  report: TrainReport | null;
  /** The study inputs snapshot (arrangement, sweeps, max_evals, method)
   *  — "method: hierarchical" picks the Training Logs' staged strip;
   *  null on pre-staged runs. */
  statics: Record<string, unknown> | null;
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
   *  training_stage: 0 baseline / 1 gate / 2 history / 3 amplify /
   *  4 today); null on pre-staged rows (the former flat sweep). */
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
 *  anchor (the page's default all-codes view). Cached briefly — the
 *  rows only change on a Run Forecast / the nightly tier. */
export async function fetchForecast(
  secType: StrategySecType,
  code: string | null = null,
  anchorDate: string | null = null,
): Promise<ForecastNextDayResponse> {
  const params = new URLSearchParams();
  if (secType) params.set("sec_type", secType);
  if (code) params.set("code", code);
  if (anchorDate) params.set("anchor_date", anchorDate);
  const qs = params.toString();
  return fetchJson<ForecastNextDayResponse>(
    `/api/strategy/forecast${qs ? `?${qs}` : ""}`,
  );
}

/** Run Forecast — submit the forecast pipeline
 *  (`python -m strategy.forecast_next_day`) to the backend (it
 *  delegates to the cluster strategist). The module is incremental and
 *  auto-links to the strategy run; resolves at the cluster ACCEPT —
 *  poll fetchStrategyProcessStatus under the forecast tag. Always a
 *  fresh POST (never cached). */
export async function runForecast(
  secType: StrategySecType,
  processIdTag?: string,
): Promise<RunStrategyResult> {
  const params = new URLSearchParams();
  if (secType) params.set("sec_type", secType);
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
