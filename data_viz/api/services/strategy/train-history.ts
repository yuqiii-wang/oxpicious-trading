/**
 * Train Model history — reads the training-process tables written by the
 * kernel trainer (`python -m strategy.factors_and_algos._kernel.train`,
 * training_store.py):
 *
 *   - strategy.algo_configs      the DEFAULT row (is_default, algo
 *     DEFAULT_PARAMS, reserved wide range) + the TRAINED rows
 *     ([train_date, 9999-12-31], written when the train gate passes).
 *   - strategy.training_runs     one header row per Train Model click
 *     (status running/completed/failed + the winner's outcome: its
 *     convolution kernels, the search / test grades and the
 *     report bundle with the train gate).
 *   - strategy.training_trials   one row per EVALUATED KERNEL of a run:
 *     the kernel payload, its training Calmar grade and the
 *     HIERARCHICAL stage that evaluated it (label_dim training_stage:
 *     0 baseline / 1 gate / 2 history / 5 scaling — 3 amplify / 4 today
 *     on runs recorded before the scalers merged; null = a pre-staged
 *     row of the former flat sweep).
 *
 * Trials are returned for the LATEST run only (keeps the payload sane;
 * the UI run selector re-fetches when the user picks an older run via
 * ?run_id=). Run headers recorded before the kernel trainer (2026-12-12)
 * stay listed but carry no winner_kernel payload of the new shape (a
 * legacy row's old matrix JSON stays — the UI renders it as legacy).
 */
import { querySqlView } from "@api/lib/sql-views";
import type { StrategySecType } from "../../../shared/types.js";
import { DEFAULT_STRATEGY_NAME } from "./_shared.js";

// ---------------------------------------------------------------------------
//  Response types (shared with the frontend api-client)
// ---------------------------------------------------------------------------
export interface TrainConfigRow {
  start_date: string | null;
  end_date: string | null;
  params: Record<string, unknown>;
  updated_at: string | null;
}

/** The history kernel's descriptors (v12, 2026-12-15) — what one lag
 *  day's per-side reading measures over the accumulated families'
 *  signals on that bar (Python _kernel.data_definitions
 *  .HISTORY_DESCRIPTORS). The TRAINER sweeps count / total / max since
 *  the same day's narrowing (SEARCHED_HISTORY_DESCRIPTORS); `any` /
 *  `mean` stay readable — a row trained before names them. */
export type HistoryDescriptorName = "any" | "count" | "total" | "mean" | "max";

/** One cell row of the history kernel's DESCRIPTOR TENSOR (v10 named the
 *  lag day's two weights; v12 added the descriptor): `buy` scales the
 *  BUY reading at t − lag of descriptor `desc` (absent = "total"), `sell`
 *  its SELL reading. */
export interface HistoryDayRow {
  lag: number;
  buy: number;
  sell: number;
  desc?: HistoryDescriptorName;
}

/** A history row recorded BEFORE 2026-12-14 — a weight per (lag,
 *  family); the frontend reader projects it onto the day matrix. */
export interface LegacyHistoryRow {
  lag: number;
  weights: Record<string, number>;
}

/** The convolution kernels — the strategy's one trained param
 *  (Python: strategy.factors_and_algos._kernel.config.KernelParams).
 *  EVENT kernels — the only ACTION sources: one GATE kernel (a weight
 *  per family at t: the custom rules + the Short-Term Movs families)
 *  and the HISTORY kernel, the descriptor tensor (v12: cells t-1..t-10 ×
 *  the descriptors any / count / total / mean / max × buy / sell; the
 *  5 × 2 day-potential matrix's `total` cells before); an agreeing
 *  history amplifies a fired gate, a disagreeing gate nullifies the
 *  history. An EMPTY gate map is the naive gate (every family 1.0 — the
 *  equal-weight blend); an EMPTY history is OFF — the NEUTRAL kernel, the
 *  production default.
 *  CONTINUOUS kernels (2026-12-13) — valuation / risk / position —
 *  read dense daily series and SCALE a fired decision's confidence
 *  (weight 0 = inert). EVERY DIM IS A RULE (v11, 2026-12-14): the
 *  payload's `continuous` list carries one `{name, weight}` row per dim
 *  (each valuation curve, each risk curve, the position) on a TRAINED
 *  kernel; a payload recorded before v11 carries the three family blocks
 *  instead; the neutral one serializes with neither. The JSON passes
 *  through unread (parseJsonAs) — the shape only types it. */
export interface KernelPayload {
  gate: Record<string, number>;
  /** Cell rows since v10 (each naming its descriptor since v12); legacy
   *  per-family rows on runs recorded before 2026-12-14. */
  history: ReadonlyArray<HistoryDayRow | LegacyHistoryRow>;
  amplify: number;
  /** v11: one row per continuous dim, inert or live. */
  continuous?: ReadonlyArray<{ name: string; weight: number }>;
  /** v11: the position dim's rolling reference window in bars. */
  position_window?: number;
  /** v8–v10 family blocks (projected onto a dim by the readers). */
  valuation?: { weight: number; valuation_type?: number | null };
  risk?: { weight: number; risk_type?: number | null; risk_sub_type?: number | null };
  position?: { weight: number; window?: number | null };
}

/** Training grade of one kernel candidate (train/loss.py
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

/** Stage C's continuous-kernel verdict — the persisted report key is
 *  `today` (training_runs.report.stages.scaling.today, runs recorded
 *  since the scaling grid, 2026-12-14): the all-off point every
 *  valuation x risk x position combination was graded against, and the
 *  best combination the grid found. */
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
 *  the persisted report key `continuous`): the dims that had data, their
 *  weight vocabulary, the dims sweep's spend, the all-inert point and
 *  the best move tried. */
export interface ContinuousDimsVerdict {
  skipped?: string;
  dims?: string[];
  levels?: number[];
  n_evals?: number;
  n_committed?: number;
  sweeps?: number;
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
 *  hierarchical stages' blocks + the report-only diagnostics. `scaling`
 *  (Stage C since 2026-12-14) is absent on runs recorded before the
 *  merge, which carry `amplify` + `today` instead. */
export interface TrainReport {
  full_series?: {
    winner?: CalmarBundle | null;
    baseline?: CalmarBundle | null;
  } | null;
  gate?: GateBlock | null;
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
   *  recorded before the kernel trainer. */
  space_size: number | null;
  best_params: Record<string, unknown> | null;
  /** The winning convolution kernels; null on pre-kernel runs (a legacy
   *  row keeps its old matrix JSON — the UI renders it as legacy). */
  winner_kernel: KernelPayload | null;
  search_metrics: CalmarBundle | null;
  test_metrics: CalmarBundle | null;
  error_text: string | null;
  report: TrainReport | null;
  /** The study inputs snapshot (arrangement, sweeps, max_evals, method,
   *  and `stages` — the stage list — since 2026-12-14) — "method:
   *  hierarchical" picks the Training Logs' staged strip; null on
   *  pre-staged runs. */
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
  /** Trials of the latest run (or the ?run_id-selected run). */
  trials: TrainTrialRow[];
  trials_run_id: number | null;
}

// ---------------------------------------------------------------------------
//  SQL — the SELECTs live in the sql views
//  strategy/train-history/{default_config,
//  trained_configs, runs, trials}
// ---------------------------------------------------------------------------
//  Helpers
// ---------------------------------------------------------------------------
// JSONB cells arrive as JSON strings (no pg codec registered in this app).
function parseJsonObj(v: unknown): Record<string, unknown> | null {
  if (v === null || v === undefined) return null;
  const parsed = typeof v === "string" ? JSON.parse(v) : v;
  return parsed && typeof parsed === "object" ? (parsed as Record<string, unknown>) : null;
}

function numOrNull(v: unknown): number | null {
  return v === null || v === undefined ? null : Number(v);
}

function strOrNull(v: unknown): string | null {
  return v === null || v === undefined ? null : String(v);
}

/** A parsed JSONB cell handed back in the Python payload's shape — the
 *  readers are defensive (a pre-kernel run's cells carry older shapes). */
function parseJsonAs<T>(v: unknown): T | null {
  return parseJsonObj(v) as unknown as T | null;
}

// Defensive date formatting: the wide-range rows carry PG date 'infinity'
// (asyncpg maps Python date(9999,12,31) <-> PG infinity), which node-pg
// hands back as the string 'infinity' / Number Infinity — new Date() on
// either would throw or yield Invalid Date.
function fmtDate(v: unknown): string | null {
  if (v === null || v === undefined) return null;
  if (typeof v === "number") {
    return Number.isFinite(v) ? new Date(v).toISOString().slice(0, 10) : "∞";
  }
  const s = String(v);
  if (s === "infinity" || s === "Infinity") return "∞";
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? s : d.toISOString().slice(0, 10);
}

function fmtTs(v: unknown): string | null {
  if (v === null || v === undefined) return null;
  const d = v instanceof Date ? v : new Date(String(v));
  return Number.isNaN(d.getTime()) ? String(v) : d.toISOString();
}

interface RawConfigRow {
  start_date: string | Date;
  end_date: string | Date;
  params: unknown;
  updated_at: string | Date | null;
}

function mapConfig(r: RawConfigRow): TrainConfigRow {
  return {
    start_date: fmtDate(r.start_date),
    end_date: fmtDate(r.end_date),
    params: parseJsonObj(r.params) ?? {},
    updated_at: fmtTs(r.updated_at),
  };
}

/** An absent kernel payload (a pre-kernel run, or a legacy matrix row) is
 *  null — the neutral kernel over any selection, same as the Python
 *  default. */
const NO_KERNEL: KernelPayload | null = null;

// ---------------------------------------------------------------------------
//  Service
// ---------------------------------------------------------------------------
export async function fetchTrainInfo(
  rawCode: string,
  rawSecType: string | undefined | null,
  strategyName: string = DEFAULT_STRATEGY_NAME,
  runId?: number | null,
): Promise<TrainInfoResponse> {
  const secType = (rawSecType as StrategySecType) ?? "index";
  const code = rawCode.trim();
  const configArgs = {
    sec_type: secType,
    sec_code: code,
    strategy_name: strategyName,
  };

  const [defaultRows, trainedRows, runRows] = await Promise.all([
    querySqlView<RawConfigRow>(
      "strategy/train-history/default_config",
      configArgs,
    ),
    querySqlView<RawConfigRow>(
      "strategy/train-history/trained_configs",
      configArgs,
    ),
    querySqlView<Record<string, unknown>>(
      "strategy/train-history/runs",
      configArgs,
    ),
  ]);

  const runs: TrainRunRow[] = runRows.map((r) => ({
    run_id: Number(r.run_id),
    status: String(r.status),
    trials: Number(r.trials),
    seed: numOrNull(r.seed),
    test_frac: Number(r.test_frac),
    started_at: fmtTs(r.started_at),
    finished_at: fmtTs(r.finished_at),
    winner_trial_no: numOrNull(r.winner_trial_no),
    space_size: numOrNull(r.space_size),
    best_params: parseJsonObj(r.best_params),
    winner_kernel: parseJsonAs<KernelPayload>(r.winner_kernel),
    search_metrics: parseJsonAs<CalmarBundle>(r.search_metrics),
    test_metrics: parseJsonAs<CalmarBundle>(r.test_metrics),
    error_text: strOrNull(r.error_text),
    report: parseJsonAs<TrainReport>(r.report),
    statics: parseJsonObj(r.statics),
    n_trials: Number(r.n_trials ?? 0),
  }));

  // Trials: for the ?run_id-selected run, else the latest run.
  const targetRunId = runId && Number.isFinite(runId)
    ? Number(runId)
    : (runs.length > 0 ? runs[0].run_id : null);

  const trialRows = targetRunId !== null
    ? await querySqlView<Record<string, unknown>>(
        "strategy/train-history/trials",
        { run_id: targetRunId },
      )
    : [];

  const trials: TrainTrialRow[] = trialRows.map((r) => ({
    run_id: Number(r.run_id),
    trial_no: Number(r.trial_no),
    kernel: parseJsonAs<KernelPayload>(r.kernel) ?? {
      gate: {},
      history: [],
      amplify: 1,
    },
    search_metrics: parseJsonAs<CalmarBundle>(r.search_metrics)
      ?? ({} as CalmarBundle),
    search_loss: Number(r.search_loss),
    constraint_ok: Boolean(r.constraint_ok),
    no_trades: Boolean(r.no_trades),
    stage: numOrNull(r.stage),
    stageLabel: strOrNull(r.stage_label),
  }));

  return {
    default: defaultRows.length > 0 ? mapConfig(defaultRows[0]) : null,
    trained: trainedRows.map(mapConfig),
    runs,
    trials,
    trials_run_id: targetRunId,
  };
}

export { NO_KERNEL };
