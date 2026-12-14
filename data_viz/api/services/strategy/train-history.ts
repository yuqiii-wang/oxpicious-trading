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
 *     convolution kernels, the search / out-of-sample grades and the
 *     report bundle with the train gate).
 *   - strategy.training_trials   one row per EVALUATED KERNEL of a run:
 *     the kernel payload, its in-sample Calmar grade and the
 *     HIERARCHICAL stage that evaluated it (label_dim training_stage:
 *     0 baseline / 1 gate / 2 history / 3 amplify / 4 today; null = a
 *     pre-staged row of the former flat sweep).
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

/** The convolution kernels — the strategy's one trained param
 *  (Python: strategy.factors_and_algos._kernel.config.KernelParams).
 *  One GATE kernel (a weight per family at t) + FIVE HISTORY 1-D kernels
 *  (one per lag t-1..t-5, a weight per family) + the AMPLIFICATION
 *  factor. The gate score Σ g_f·sig_f[t] is the ONLY action source; an
 *  agreeing history amplifies the gate, a disagreeing gate nullifies the
 *  history. An EMPTY gate map is the naive gate (every family 1.0 — the
 *  equal-weight blend); history kernels with no weights are OFF — the
 *  NEUTRAL kernel, the production default. PLUS the THREE TODAY KERNELS
 *  (2026-12-13): confidence scalers reading today only (valuation / risk /
 *  position — weight 0 = inert); a kernel whose today kernels are all
 *  inert serializes WITHOUT those blocks, so they are optional here. The
 *  JSON passes through unread (parseJsonAs) — the shape only types it. */
export interface KernelPayload {
  gate: Record<string, number>;
  history: ReadonlyArray<{ lag: number; weights: Record<string, number> }>;
  amplify: number;
  valuation?: { weight: number; valuation_type?: number | null };
  risk?: { weight: number; risk_type?: number | null; risk_sub_type?: number | null };
  position?: { weight: number; window?: number | null };
}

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
  /** `today` (Stage D) is absent on runs recorded before 2026-12-13. */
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
   *  recorded before the kernel trainer. */
  space_size: number | null;
  best_params: Record<string, unknown> | null;
  /** The winning convolution kernels; null on pre-kernel runs (a legacy
   *  row keeps its old matrix JSON — the UI renders it as legacy). */
  winner_kernel: KernelPayload | null;
  search_metrics: CalmarBundle | null;
  oos_metrics: CalmarBundle | null;
  error_text: string | null;
  report: TrainReport | null;
  /** The study inputs snapshot (arrangement, sweeps, max_evals,
   *  method) — "method: hierarchical" picks the Training Logs' staged
   *  strip; null on pre-staged runs. */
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
    oos_frac: Number(r.oos_frac),
    started_at: fmtTs(r.started_at),
    finished_at: fmtTs(r.finished_at),
    winner_trial_no: numOrNull(r.winner_trial_no),
    space_size: numOrNull(r.space_size),
    best_params: parseJsonObj(r.best_params),
    winner_kernel: parseJsonAs<KernelPayload>(r.winner_kernel),
    search_metrics: parseJsonAs<CalmarBundle>(r.search_metrics),
    oos_metrics: parseJsonAs<CalmarBundle>(r.oos_metrics),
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
