/**
 * TrainLogsDialog — "Training Logs" view of the Train Model split button's
 * dropdown.
 *
 * Shows one training run's process from strategy.training_runs +
 * strategy.training_trials (written by training_store.py):
 *   - Run selector (latest 10) + status + the winner's kernels.
 *   - The run's TRAINING STEPS strip (TrainRunReport) — the steps are
 *     CLICKABLE, and the selected step's own detail panel renders below.
 *     STAGED runs (statics.method === "hierarchical", 2026-12-12) render
 *     the hierarchical search's steps — six since 2026-12-14:
 *       1 · Baselines — the gate-only naive vs the full-naive kernel;
 *       2 · Stage A · Families — the gate weights' sweep (history off),
 *           the family selection;
 *       3 · Stage B · History — the history tensor's sweep at the frozen
 *           gate (100 cells: the buy / sell weight of each lag day
 *           t-1..t-10 under each of the five descriptors), the temporal
 *           structure;
 *       4 · Stage C · Scaling — ONE exhaustive grid: the amplification
 *           factor at the continuous kernels inert, then every valuation
 *           × risk × position combination at it (the stage's own
 *           verdict says when none beat all-inert);
 *       5 · Grade — the winner's test Calmar grade (+ risk);
 *       6 · Ship gate — trained vs the gate-only baseline on the
 *           untouched test span, the only ship decision.
 *     A run recorded 2026-12-12..14 keeps its seven steps (the
 *     amplification and the continuous kernels as two stages, Stage C ·
 *     Amplify → Stage D · Today — the strip follows the run's own
 *     record). Pre-staged runs render the legacy flat sweep's four steps
 *     (Baselines / Sweep / Grade / Gate) unchanged.
 *
 * Runs recorded before the kernel trainer (2026-12-12) keep their header
 * (a legacy row's matrix JSON stays in winner_kernel) but list no kernel
 * trials — the panels say so when one is selected.
 *
 * The ORACLE mode's runs (recorded by the oracle's OWN trainer,
 * `_oracle.train`, statics.method "exhaustive") render the oracle's four
 * steps — Baselines → Sweep → Grade → Gate, read the way the page reads
 * an account (annualized return, account PNL, worst account drawdown) —
 * with their own per-step panels (TrainLogsOracle); the kernel panels
 * never read an oracle run.
 */
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  Dialog,
  DialogContent,
  DialogTitle,
  MenuItem,
  Stack,
  TextField,
  Tooltip,
  Typography,
} from "@mui/material";
import ExpandedTable, { type ExpandedTableColumn } from "@/shared/components/ExpandedTable";
import KeyValueTable, { type KeyValueRow } from "@/shared/components/key-value-table";
import {
  fetchTrainInfo,
  type CalmarBundle,
  type DeltaCiRow,
  type GateBlock,
  type GateUncertainty,
  type TrainDiagnostics,
  type TrainInfoResponse,
  type TrainRunRow,
  type TrainStageBlock,
  type TrainTrialRow,
} from "@/lib/api-client";
import { fmtDateTimeShanghai } from "@/shared/datetime";
import type { StrategySecType } from "@shared/types";
import { dimColLabel, dimMeta, sortDimNames } from "@/shared/components/kernel-weights/kernelDims";
import { TrainingSteps } from "./TrainRunReport";
import { RuleChip, StepPanel } from "./TrainStepPanel";
import { OracleStepDetail } from "./TrainLogsOracle";
import { WalkForwardFolds } from "./TrainLogsWalkForward";
import { isEarlierOracleRun, isOracleRun, oracleKnobs, readOracleModel, ORACLE_ALGO } from "./oracleModel";
import {
  LEGACY_STEP_IDS,
  STEP_BASELINES,
  isTrainingStepId,
  ruleKind,
  stageCodeOf,
  stageHeadingOf,
  stageOfStep,
  stepIdsOf,
  type StageKey,
  type TrainingStepId,
} from "./trainingSteps";
import {
  HISTORY_CELLS,
  HISTORY_DESCRIPTORS,
  HISTORY_LAGS,
  KERNEL_LEVELS_TEXT,
  SEARCHED_HISTORY_CELLS,
  SEARCHED_HISTORY_DESCRIPTORS,
  SIGNAL_LEVELS_TEXT,
  activeContinuousDims,
  continuousDimWeightOf,
  continuousVerdict,
  fmtLagDay,
  fmtLevel,
  fmtNum,
  fmtPct,
  gateWeightsOf,
  hasLegacyHistory,
  historyCoordKey,
  historySpaceOf,
  historyWeightsOf,
  isFourStepGate,
  isGridScaling,
  isNaiveHistory,
  isNeutralKernel,
  isStagedRun,
  listedDims,
  parseKernel,
  parseHistoryCoordKey,
  type KernelView,
} from "@/shared/components/kernel-weights/kernels";

export interface TrainLogsDialogProps {
  open: boolean;
  onClose: () => void;
  code: string;
  secType: StrategySecType;
  strategyName: string;
}

const KERNEL_GROUP = "Kernels — weight per family";
/** The amplification column heads its own group (it scales no family). */
const AMP_GROUP = "Kernels — amplify";
/** The history kernel's coordinates — the DESCRIPTOR TENSOR: one cell per
 *  (lag day, descriptor, side), shown as one MOVED-CELL column (Stage B)
 *  and one compact face per lag day. */
const DAY_GROUP = "Kernels — history · descriptor tensor";
/** The scaler stage's own coordinates: the continuous dims are not
 *  families, so they head their own column group. */
const CONTINUOUS_GROUP = "Kernels — continuous dims (the scalers)";

const DAY_FACE_INFO =
  "The HISTORY kernel — the descriptor tensor. Per lag day t-1..t-10, the cells that carry weight, one per descriptor: " +
  "<descriptor>{b <weight> · s <weight>} (b = the BUY reading's weight, s = the SELL reading's). " +
  "A lag day's readings measure the gate's families' signals on that bar per side — any (did it fire), count (the fired families' gate weight), " +
  "total (their gate-weighted confidence), mean and max (the fired signals' average and strongest confidence). " +
  "A descriptor not named is not read that day; \"—\" = the day is out of the history.";

const DAY_MOVE_INFO =
  "Stage B's coordinate sweep: each trial moves ONE cell (lag day, descriptor, side) against the kernel it is graded with — " +
  "the stage's best so far (the last trial that set a new minimum loss), or the stage's seed before the first commit. " +
  "\"t-8:max:sell 0 → 2\": the max-confidence reading's SELL side on lag day 8 went from weight 0 to 2. " +
  "The seed is the better of the Stage-A winner (history off) and that gate with the naive history on (every lag day's total reading at weight 1).";
const SEARCH_GROUP = "Sweep — training · Calmar";

const SEARCH_LOSS_INFO =
  "The loss the coordinate sweep minimized on the training span. A DD-feasible candidate → −Calmar (lower is better). " +
  "A violating candidate → 100 + 20·deficit − min(Calmar, 10), so a candidate closer to the 25% rule ranks better. " +
  "A candidate that never trades → 1000 — worse than any candidate that trades.";

const BEST_SO_FAR_INFO =
  "Running minimum of the loss over the candidates evaluated so far (★ = this candidate is the best so far). " +
  "Each sweep pass re-tries a weight in the context the committed moves built, so the running minimum steps down " +
  "in cliffs — most evaluations leave it unchanged (the loss is piecewise constant in the weights).";

function statusColor(status: string): "success" | "error" | "warning" {
  if (status === "completed") return "success";
  if (status === "failed") return "error";
  return "warning";
}

/** A run's timestamp in exchange wall clock ("2026-Dec-10 13:29:26") —
 *  the API hands back UTC ISO strings. */
function fmtTime(iso: string | null): string {
  return iso ? fmtDateTimeShanghai(iso) : "–";
}

/** Run-selector label — what the run ACTUALLY executed (an oracle-trainer
 *  run carries the oracle model block in its "kernel" cell: the default
 *  keeping its seat, or a model the grid found). */
function runLabel(r: TrainRunRow): string {
  if (isOracleRun(r)) {
    const model = r.winner_kernel ? readOracleModel(r.winner_kernel) : null;
    return !model
      ? `${r.n_trials} evaluated`
      : r.winner_trial_no === 0
        ? `${r.n_trials} evaluated · default confirmed`
        : `${r.n_trials} evaluated · trained (${oracleKnobs(model)})`;
  }
  if (isEarlierOracleRun(r)) {
    return `${r.n_trials} evaluated · curve grid · before the swing account`;
  }
  const kernel = r.winner_kernel ? parseKernel(r.winner_kernel) : null;
  return kernel && !isNeutralKernel(kernel)
    ? `${r.n_trials} evaluated · trained`
    : r.winner_kernel
      ? `${r.n_trials} evaluated · neutral retained`
      : "recorded before the kernel trainer";
}

// ---------------------------------------------------------------------------
//  Column builders — one set per step (the per-step detail tables)
// ---------------------------------------------------------------------------

/** The Trial column — baseline/winner marks; shared by the trials table. */
function trialColumn(
  winnerTrialNo: number | null,
): ExpandedTableColumn<TrainTrialRow> {
  return {
    key: "trial",
    label: "Trial",
    width: 100,
    render: (t) => {
      const marks: string[] = [];
      if (t.trial_no <= 1) marks.push("baseline");
      if (t.trial_no === winnerTrialNo) marks.push("winner");
      return (
        <Box component="span" sx={{ fontFamily: "monospace", fontWeight: 700 }}>
          {t.trial_no}
          {marks.length > 0 && (
            <Typography component="span" color="text.secondary" sx={{ ml: 0.75, fontWeight: 400 }}>
              {`← ${marks.join(" · ")}`}
            </Typography>
          )}
        </Box>
      );
    },
  };
}

/** A kernel weight cell — "0" muted, a weight that counts bold (the
 *  nine-step signal levels carry quarter steps, so no toFixed(1)). */
function weightCell(w: number): ReactNode {
  return (
    <Typography
      component="span"
      sx={{
        fontFamily: "monospace",
        fontWeight: 700,
        color: Math.abs(w) < 1e-9 ? "text.disabled" : "primary.main",
      }}
    >
      {fmtLevel(w)}
    </Typography>
  );
}

/** The kernel weight columns — one per name (grouped): the gate's
 *  families. `group` names the layered header the columns sit under
 *  (default: the per-family group's `label` sub-header). */
function weightColumns(
  families: readonly string[],
  weightOf: (t: TrainTrialRow) => Record<string, number>,
  label: string,
  group: string = `${KERNEL_GROUP} · ${label}`,
): ExpandedTableColumn<TrainTrialRow>[] {
  return families.map((family) => ({
    key: `w:${label}:${family}`,
    label: family,
    group,
    align: "right" as const,
    width: 52,
    render: (t: TrainTrialRow) => weightCell(weightOf(t)[family] ?? 0),
  }));
}

/** The continuous dims' columns — a trial's weight on each dim the
 *  scaler stage swept (EVERY DIM IS A RULE): the header's compact label
 *  tooltips the dim's registry name and what it reads at today. */
function dimColumns(dims: readonly string[]): ExpandedTableColumn<TrainTrialRow>[] {
  return dims.map((name) => {
    const label = dimColLabel(name);
    return {
      key: `dim:${name}`,
      label,
      group: CONTINUOUS_GROUP,
      align: "right" as const,
      width: Math.max(56, label.length * 7.2 + 20),
      info: `${name} — ${dimMeta(name)?.reads ?? "a dim the registry does not list"}. 0 = inert`,
      render: (t: TrainTrialRow) => weightCell(continuousDimWeightOf(parseKernel(t.kernel), name)),
    };
  });
}

/** The cells two kernels differ in — "t-8:max:sell 0 → 2" per changed
 *  (lag day, descriptor, side), by coordinate. */
function movedCells(before: KernelView, after: KernelView): string[] {
  const beforeWeights = historyWeightsOf(before);
  const afterWeights = historyWeightsOf(after);
  const out: string[] = [];
  for (const key of new Set([...beforeWeights.keys(), ...afterWeights.keys()])) {
    const cell = parseHistoryCoordKey(key);
    if (!cell) continue;
    const w0 = beforeWeights.get(key) ?? 0;
    const w1 = afterWeights.get(key) ?? 0;
    if (Math.abs(w1 - w0) > 1e-9) {
      out.push(`${historyCoordKey(cell.lag, cell.desc, cell.side)} ${fmtLevel(w0)} → ${fmtLevel(w1)}`);
    }
  }
  return out.sort();
}

/** The history cell each Stage B trial MOVED against the kernel it was
 *  graded with (DAY_MOVE_INFO) — trial_no → the move's face. The
 *  incumbent is the lowest-loss kernel so far: the stage's seed — the
 *  better of the Stage-A winner (history off; a block above the
 *  history stage's rows) and that gate with the naive history on (the
 *  trainer grades it right before the stage's sweep, outside the
 *  stage's own rows — it is looked up among the run's earlier trials by
 *  its kernel: every lag day's total reading at weight 1) — then every
 *  trial that set a new minimum. A trial that is not a one-cell move
 *  off its incumbent (a pre-matrix run's projected rows) reads "–".
 *  Null for any stage but the history stage. */
function historyMoves(
  stageKey: StageKey,
  stageTrials: readonly TrainTrialRow[],
  trials: readonly TrainTrialRow[],
  gateBlock: TrainStageBlock | null | undefined,
): ReadonlyMap<number, string> | null {
  if (stageKey !== "history" || stageTrials.length === 0) return null;
  const firstStageTrialNo = stageTrials[0].trial_no;
  const gateWinner = gateBlock?.kernel ? parseKernel(gateBlock.kernel) : null;
  const seedTrial = [...trials].reverse().find(
    (t) => t.trial_no < firstStageTrialNo && isNaiveHistory(parseKernel(t.kernel)),
  ) ?? null;
  const naiveSeed = seedTrial ? parseKernel(seedTrial.kernel) : null;
  const naiveLoss = seedTrial ? seedTrial.search_loss : Number.POSITIVE_INFINITY;
  const gateLoss = gateWinner && typeof gateBlock?.search_loss === "number"
    ? gateBlock.search_loss
    : Number.POSITIVE_INFINITY;
  let incumbent: KernelView | null = naiveLoss < gateLoss ? naiveSeed : gateWinner;
  let bestLoss = Math.min(naiveLoss, gateLoss);
  const out = new Map<number, string>();
  for (const t of stageTrials) {
    const kernel = parseKernel(t.kernel);
    if (!kernel) continue;
    if (isNaiveHistory(kernel)) {
      out.set(t.trial_no, `naive history on — ${kernel.history.length} total cells × 1 (the seed alternative)`);
    } else {
      const moved = incumbent ? movedCells(incumbent, kernel) : [];
      out.set(t.trial_no, moved.length === 1 ? moved[0] : "–");
    }
    if (t.search_loss < bestLoss) {
      bestLoss = t.search_loss;
      incumbent = kernel;
    }
  }
  return out;
}

/** The history kernel's lag-day columns — a trial's live cells on each
 *  lag day as one compact face (fmtLagDay; a legacy per-family row shows
 *  its projection on the total reading). */
function dayColumns(): ExpandedTableColumn<TrainTrialRow>[] {
  return HISTORY_LAGS.map((lag) => ({
    key: `day:${lag}`,
    label: `t-${lag}`,
    group: DAY_GROUP,
    width: 132,
    info: DAY_FACE_INFO,
    render: (t: TrainTrialRow) => {
      const face = fmtLagDay(parseKernel(t.kernel), lag);
      const cell = (
        <Typography
          component="span"
          sx={{ fontFamily: "monospace", whiteSpace: "nowrap", color: face ? "text.primary" : "text.disabled" }}
        >
          {face || "—"}
        </Typography>
      );
      return face ? <Tooltip title={face}>{cell}</Tooltip> : cell;
    },
  }));
}

/** Stage B's MOVED-CELL column — the one history cell the trial changed
 *  against its incumbent (historyMoves). */
function dayMoveColumn(
  moves: ReadonlyMap<number, string>,
): ExpandedTableColumn<TrainTrialRow> {
  return {
    key: "day:move",
    label: "moved cell",
    group: DAY_GROUP,
    width: 168,
    info: DAY_MOVE_INFO,
    render: (t: TrainTrialRow) => {
      const face = moves.get(t.trial_no) ?? "–";
      return (
        <Typography
          component="span"
          sx={{
            fontFamily: "monospace",
            color: face === "–" ? "text.disabled" : "primary.main",
            fontWeight: face === "–" ? 400 : 700,
          }}
        >
          {face}
        </Typography>
      );
    },
  };
}

/** Step 1+2 · Baselines + Sweep — every evaluated candidate, in trial
 *  order, graded on the training span by Calmar. Trials 0-1 are the baselines.
 *  `dims` adds the continuous dims' weight columns (the scaler stage's
 *  own coordinates, between the amplification and the sweep grades).
 *  `moves` (the history stage only) adds the cell each trial moved and
 *  re-orders the table for the way that ledger reads — "which cell
 *  moved → did it improve": Trial · moved cell · the grades, then the
 *  kernel's columns (the frozen gate, the lag-day faces, the
 *  amplification). With 100 history coordinates the kernel's columns
 *  alone run wider than the dialog, and the grades would otherwise sit
 *  a long horizontal scroll away from the move they grade. */
function sweepColumns(
  families: readonly string[],
  incumbent: ReadonlyMap<number, { best: number; isBest: boolean }>,
  winnerTrialNo: number | null,
  dims: readonly string[] = [],
  moves: ReadonlyMap<number, string> | null = null,
): ExpandedTableColumn<TrainTrialRow>[] {
  const amp: ExpandedTableColumn<TrainTrialRow> = {
    key: "amp",
    label: "amp",
    group: AMP_GROUP,
    align: "right",
    width: 40,
    render: (t) => {
      const kernel = parseKernel(t.kernel);
      return kernel ? fmtLevel(kernel.amplify) : "–";
    },
  };
  const gate = weightColumns(families, (t) => {
    const kernel = parseKernel(t.kernel);
    return kernel ? gateWeightsOf(kernel, families) : {};
  }, "gate");
  const days = dayColumns();
  if (moves) {
    return [
      trialColumn(winnerTrialNo),
      dayMoveColumn(moves),
      ...searchColumns(incumbent),
      ...gate,
      ...days,
      amp,
    ];
  }
  return [
    trialColumn(winnerTrialNo),
    ...gate,
    ...days,
    amp,
    ...dimColumns(dims),
    ...searchColumns(incumbent),
  ];
}

/** The sweep grades — the training loss, the stage-local best-so-far and
 *  the Calmar bundle's headline numbers. */
function searchColumns(
  incumbent: ReadonlyMap<number, { best: number; isBest: boolean }>,
): ExpandedTableColumn<TrainTrialRow>[] {
  return [
    {
      key: "loss",
      label: "Loss",
      group: SEARCH_GROUP,
      align: "right",
      info: SEARCH_LOSS_INFO,
      render: (t) => fmtNum(t.search_loss, 3),
    },
    {
      key: "best",
      label: "Best so far",
      group: SEARCH_GROUP,
      align: "right",
      info: BEST_SO_FAR_INFO,
      render: (t) => {
        const inc = incumbent.get(t.trial_no);
        return inc?.isBest ? `★ ${fmtNum(inc.best, 3)}` : fmtNum(inc?.best, 3);
      },
    },
    {
      key: "calmar",
      label: "Calmar",
      group: SEARCH_GROUP,
      align: "right",
      render: (t) => fmtNum(t.search_metrics.calmar),
    },
    {
      key: "ret",
      label: "Return",
      group: SEARCH_GROUP,
      align: "right",
      render: (t) => fmtPct(t.search_metrics.total_return),
    },
    {
      key: "trades",
      label: "Trades",
      group: SEARCH_GROUP,
      align: "right",
      render: (t) => String(t.search_metrics.n_trades),
    },
    {
      key: "rule",
      label: "DD rule",
      group: SEARCH_GROUP,
      render: (t) => <RuleChip kind={ruleKind(t)} />,
    },
  ];
}

// ---------------------------------------------------------------------------
//  The per-step detail panels (the selected step's own view — the shared
//  StepPanel chrome + RuleChip live in TrainStepPanel, used by the oracle
//  trainer's panels too)
// ---------------------------------------------------------------------------

/** Step 1 · Baselines — the two reference kernel sets and their training
 *  grades (the staged search's Stage-A seed / the flat sweep's seed). */
function BaselinesDetail({
  run,
  trials,
}: {
  run: TrainRunRow;
  trials: TrainTrialRow[];
}) {
  const baselines = trials.filter((t) => t.trial_no <= 1);
  const staged = isStagedRun(run);
  return (
    <StepPanel
      title="Baselines — the reference kernel sets"
      caption={
        <>
          Two reference sets are graded first on the training span: the gate-only naive kernel
          (the production default — today&apos;s equal-weight blend, no temporal memory) and the
          full-naive kernel (every lag day&apos;s total-confidence buy / sell reading at weight 1.0, amplification 1 — the unshaped temporal sum).
          {staged
            ? " The gate-only naive SEEDS Stage A — the search starts on the trading, drawdown-feasible production default; the full-naive is the reference the staged search has to beat."
            : " The better one SEEDS the sweep, so the search always starts on a trading, drawdown-feasible point."}
        </>
      }
    >
      <Box sx={{ width: "fit-content", maxWidth: "100%" }}>
        <KeyValueTable
          rows={baselines.map((t) => ({
            label: t.trial_no === 0
              ? "gate-only naive (the production default)"
              : "full-naive kernel (every lag day's total reading × 1)",
            value: `loss ${fmtNum(t.search_loss, 3)} · Calmar ${fmtNum(t.search_metrics.calmar)}`
              + ` · return ${fmtPct(t.search_metrics.total_return)} · DD ${fmtPct(t.search_metrics.max_dd_pct)}`
              + ` · ${t.search_metrics.n_trades} trades`,
          }))}
        />
      </Box>
      {baselines.length < 2 && run.status === "running" && (
        <Alert severity="info">The baselines are written when the run finishes.</Alert>
      )}
    </StepPanel>
  );
}

/** The current Stage B caption — the searched descriptor tensor's sweep. */
const TENSOR_HISTORY_CAPTION =
  `Stage B — TEMPORAL STRUCTURE: the Stage-A gate is frozen and the HISTORY kernel's DESCRIPTOR TENSOR sweeps — ${SEARCHED_HISTORY_CELLS} cells, the buy and the sell weight of each lag day t-1..t-10 under each of the three searched descriptors ` +
  `count / total / max (each through ${KERNEL_LEVELS_TEXT}). A lag day's readings are already aggregated by the gate — over the gate's families' signals on that bar: the signal count (count), the total confidence (total — the day potential) ` +
  "and the strongest single signal's confidence (max) — so the stage asks per cell, not per family, whether a recent BUY or SELL climate adds predictive value over the gate alone. " +
  "(The registry also lists any / mean; they were retired from the search on 2026-12-15 and a kernel trained before that still names them.) " +
  "Seeded from the better of the Stage-A winner and that gate with the naive history on (every lag day's total reading at weight 1). " +
  "No improvement → the history stays OFF (no additional value demonstrated).";

/** A Stage B recorded on an earlier history space describes that run,
 *  not the current method (kernels.historySpaceOf). */
const EARLIER_HISTORY_CAPTIONS: Record<"tensor5" | "matrix" | "family", string> = {
  tensor5:
    `Stage B — TEMPORAL STRUCTURE (recorded on 2026-12-15 before the descriptor set was narrowed to count / total / max): the Stage-A gate was frozen and the tensor's ${HISTORY_CELLS} cells swept — the buy and the sell weight of each lag day t-1..t-10 under each of the five descriptors ` +
    `any / count / total / mean / max (each through ${KERNEL_LEVELS_TEXT}). Runs trained since sweep the ${SEARCHED_HISTORY_CELLS} searched cells instead.`,
  matrix:
    "Stage B — TEMPORAL STRUCTURE (recorded 2026-12-14 on the day-potential matrix, before the descriptor tensor): the Stage-A gate was frozen and the matrix's ten day weights swept — the buy and the sell weight of each lag day t-1..t-5, " +
    `the total-confidence reading alone (each through ${KERNEL_LEVELS_TEXT}). Seeded from the better of the Stage-A winner and that gate with the naive history on. ` +
    "Runs trained since 2026-12-15 sweep the descriptor tensor instead.",
  family:
    "Stage B — TEMPORAL STRUCTURE (recorded before the day-potential matrix): the Stage-A gate was frozen and each (lag, family) history weight swept 0 / 0.5 / 1 / 2 — one coordinate per family per lag day, " +
    "more than one sweep's budget could cover. Seeded from the better of the Stage-A winner and that gate with the naive history on. " +
    "The table's day columns show each row PROJECTED onto the total-confidence reading (buy = sell = the mean family weight); runs trained since 2026-12-14 sweep aggregated cells instead.",
};

/** Steps 2.. — Stage A / B / C (and the two former scaler stages of
 *  runs recorded before 2026-12-14): the stage's summary (its report
 *  block) and the trials IT evaluated, in trial order, with the
 *  stage-local best-so-far. Every stage's table carries the whole kernel
 *  (the gate families, the history's live cells per lag day, the
 *  amplification) with the grades last; the history stage's leads with
 *  the cell each trial moved and puts the grades right after it (its
 *  kernel columns are the widest), and the scaler stages' adds the
 *  continuous kernels' weight columns (their own coordinates). */
function StageDetail({
  stageKey,
  run,
  trials,
  families,
  secType,
}: {
  stageKey: StageKey;
  run: TrainRunRow;
  trials: TrainTrialRow[];
  families: readonly string[];
  secType: StrategySecType;
}) {
  const stageCode = stageCodeOf(stageKey);
  const block = run.report?.stages?.[stageKey] ?? null;
  const stageTrials = useMemo(
    () => trials.filter((t) => t.stage === stageCode),
    [trials, stageCode],
  );
  /** The running minimum over THIS stage's trials only (each stage
   *  sweeps from its own seed). */
  const incumbent = useMemo(() => {
    const map = new Map<number, { best: number; isBest: boolean }>();
    let best = Number.POSITIVE_INFINITY;
    for (const t of stageTrials) {
      const isBest = t.search_loss < best;
      if (isBest) best = t.search_loss;
      map.set(t.trial_no, { best, isBest });
    }
    return map;
  }, [stageTrials]);
  /** The continuous dims the scaler stage swept — the report's own list
   *  (every dim a rule, since 2026-12-14); a run recorded before it named
   *  three whole kernels, so its dims are read off the trials' blocks
   *  (projected onto the dims their codes named). */
  const dims = useMemo((): readonly string[] => {
    if (stageKey !== "scaling" && stageKey !== "today") return [];
    const swept = block?.continuous?.dims;
    if (swept && swept.length > 0) return swept;
    const names = new Set<string>();
    for (const t of stageTrials) {
      for (const d of listedDims(parseKernel(t.kernel, secType))) names.add(d.name);
    }
    return sortDimNames([...names].map((name) => ({ name }))).map((d) => d.name);
  }, [stageKey, block, stageTrials, secType]);
  /** The history cell each Stage B trial moved (null on the other
   *  stages) — the seed's other half is the Stage-A winner's kernel. */
  const gateBlock = run.report?.stages?.gate ?? null;
  const moves = useMemo(
    () => historyMoves(stageKey, stageTrials, trials, gateBlock),
    [stageKey, stageTrials, trials, gateBlock],
  );
  /** Which history space a Stage B swept — the current tensor, or an
   *  earlier one its caption and "Space" row describe. */
  const historySpace = stageKey === "history" ? historySpaceOf(block, trials) : null;
  const columns = useMemo(
    () => sweepColumns(families, incumbent, block?.winner_trial_no ?? null, dims, moves),
    [families, incumbent, block?.winner_trial_no, dims, moves],
  );
  /** A run recorded before the day-potential matrix stores a weight per
   *  (lag, family) — its day columns show each row's projection. */
  const legacyHistory = useMemo(
    () => stageTrials.some((t) => hasLegacyHistory(parseKernel(t.kernel))),
    [stageTrials],
  );
  const stageCaptions: Record<StageKey, string> = {
    gate: `Stage A — FAMILY SELECTION: coordinate sweeps over the gate weights alone (each through the nine steps ${SIGNAL_LEVELS_TEXT}) with the history completely OFF. The gate is optimized first and alone so it establishes the underlying signal quality — the history cannot compensate for a weak gate here. A family zeroed here is out of the blend. The custom rules have their own gate coordinate: a gate action source, never a history input.`,
    history: TENSOR_HISTORY_CAPTION,
    amplify: "Stage C — AMPLIFICATION: gate + history frozen, the factor sweeps its calibration grid 0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2. Optimized last — the right range depends on the confidence distribution the first two stages produce. (Runs recorded before 2026-12-14: the amplification and the continuous kernels are one Stage C scaling stage since.)",
    today: "Stage D — CONTINUOUS KERNELS (the stage was recorded as Stage D · Today): the Stage-C decision structure (gate, history, amplification) is frozen and the three continuous kernels' weights sweep 0 / 0.5 / 1 / 2 — valuation (cheap scales the BUY up and the SELL down, dear the other way), risk (low risk scales the BUY up and the SELL down, high risk the other way) and position (a light book encourages the BUY, a full one the SELL — the strategy's own rolling holding). They only SCALE the confidence the frozen kernels produced — the gate alone decides whether a signal fires, and a fired signal is kept within [threshold, 100] on its side: they never fire an action, never cancel one, never flip a side and never enter the history. Seeded from the Stage-C winner with the continuous kernels inert; no improvement → they stay inert. (Runs recorded before 2026-12-14.)",
    scaling: "Stage C — SCALING (since 2026-12-14, one stage for both confidence scalers): gate + history frozen. The amplification factor sweeps its grid first at the continuous dims inert (0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2 — how hard an agreeing history pushes the blended confidence), then the continuous DIMS' coordinate sweeps at that amplification — EVERY DIM IS A RULE: each valuation curve (the PE, the PE ratio, the equity-bond premium), each roof/floor risk curve (four slopes, four range positions) and the position carries its own weight through 0 / 0.5 / 1 / 2, up to three passes — then the amplification again at the chosen dims. The dims only SCALE the confidence the frozen kernels produced — the gate alone decides whether a signal fires, and a fired signal is kept within [threshold, 100] on its side: they never fire an action, never cancel one, never flip a side and never enter the history. No dim move beats the all-inert point → they stay inert.",
  };
  // A Stage C recorded while the stage was an exhaustive grid (before
  // every dim became a rule): the panel describes the grid that run ran.
  const gridCaption = "Stage C — SCALING (recorded 2026-12-14 while the stage was an exhaustive grid, before every dim became a rule): gate + history frozen, ONE exhaustive grid — the amplification factor at the continuous kernels inert (0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2), then every valuation × risk × position combination (0 / 0.5 / 1 / 2 each, 64 points) at that amplification, then the amplification again at the chosen weights. The grid is fixed in size and never truncated. The continuous kernels only SCALE the confidence the frozen kernels produced — the gate alone decides whether a signal fires, and a fired signal is kept within [threshold, 100] on its side: they never fire an action, never cancel one, never flip a side and never enter the history. No combination beats the all-inert point → they stay inert.";
  const summaryRows: KeyValueRow[] = [{ label: "Seed", value: block?.seed ?? "–" }];
  if (block?.skipped) {
    summaryRows.push({ label: "Skipped", value: block.skipped });
  } else if (block) {
    summaryRows.push(
      { label: "Coordinates", value: String(block.n_coordinates ?? 0) },
      { label: "Evaluated", value: String(block.n_evals ?? 0) },
      { label: "Committed moves", value: String(block.n_committed ?? 0) },
    );
    if (historySpace === "tensor" || historySpace === "tensor5") {
      const five = historySpace === "tensor5";
      summaryRows.push({
        label: "Space",
        value: `${five ? HISTORY_CELLS : SEARCHED_HISTORY_CELLS} cells — ${HISTORY_LAGS.length} lag days × `
          + `${five ? HISTORY_DESCRIPTORS.length : SEARCHED_HISTORY_DESCRIPTORS.length} descriptors `
          + `(${(five ? HISTORY_DESCRIPTORS.map((d) => d.name) : SEARCHED_HISTORY_DESCRIPTORS).join(" / ")}) × buy / sell`,
      });
    } else if (historySpace) {
      summaryRows.push({
        label: "Space",
        value: historySpace === "matrix"
          ? "10 day weights — 5 lag days × buy / sell (the total-confidence reading alone)"
          : `5 lag days × ${block.n_coordinates ?? 0} / 5 families — a weight per (lag, family)`,
      });
    }
    if (stageKey === "scaling" && block.grid) {
      summaryRows.push({ label: "Blocks", value: gridFace(block) });
    }
    if (stageKey === "scaling" && (block.continuous || block.today)) {
      summaryRows.push({
        label: isGridScaling(block) ? "Continuous kernels" : "Continuous dims",
        value: continuousFace(block),
      });
    }
    const swept = stageKey === "scaling" ? block.continuous : undefined;
    if (swept && !swept.skipped) {
      summaryRows.push({
        label: "Dim sweeps",
        value: `${swept.sweeps ?? 0} pass(es) over ${swept.dims?.length ?? 0} dims · ${swept.n_committed ?? 0} committed dim move(s)`,
      });
    }
    summaryRows.push({
      label: "Stage winner",
      value: block.winner_trial_no !== null && block.winner_trial_no !== undefined
        ? `trial #${block.winner_trial_no} · loss ${fmtNum(block.search_loss, 3)}`
        : "–",
    });
  }
  // A completed run without the block was recorded before the stage.
  const noBlock = run.status === "running"
    ? "The stage's summary is written when the run finishes."
    : "No stage block recorded — this run was recorded before the stage existed.";
  // A Stage B on an earlier history space (a weight per (lag, family),
  // then the 5 × 2 day matrix, then the five-descriptor tensor) describes
  // that run, not the current method. A Stage A recorded on the four-step
  // signal weights describes what it swept; so does a Stage C recorded as
  // an exhaustive grid.
  const fourStepGate = stageKey === "gate" && isFourStepGate(stageTrials);
  const earlierHistory = historySpace && historySpace !== "tensor"
    ? EARLIER_HISTORY_CAPTIONS[historySpace]
    : null;
  const caption = earlierHistory
    ?? (stageKey === "scaling" && isGridScaling(block)
      ? gridCaption
      : fourStepGate
        ? "Stage A — FAMILY SELECTION (recorded before the nine-step signal weights): coordinate sweeps over the gate weights alone — each through 0 / 0.5 / 1 / 2 — with the history completely OFF. The gate is optimized first and alone so it establishes the underlying signal quality — the history cannot compensate for a weak gate here. A family zeroed here is out of the blend. The custom rules have their own gate coordinate: a gate action source, never a history input."
        : stageCaptions[stageKey]);
  return (
    <StepPanel
      // The stored block's title already names its stage ("Stage C — …");
      // the plain heading stands in only before a block exists.
      title={block
        ? `${block.title} (${stageTrials.length} trials)`
        : `Stage ${stageHeadingOf(stageKey)} (${stageTrials.length} trials)`}
      caption={caption}
    >
      {block ? (
        <Box sx={{ width: "fit-content", maxWidth: "100%" }}>
          <KeyValueTable rows={summaryRows} />
        </Box>
      ) : (
        <Alert severity="info">{noBlock}</Alert>
      )}
      {legacyHistory && (
        <Alert severity="info">
          This run was recorded before the day-potential matrix — its history stored a weight per (lag, family).
          The day columns show each row PROJECTED onto the total-confidence reading (buy = sell = the mean family weight).
        </Alert>
      )}
      {stageTrials.length > 0 && (
        <ExpandedTable<TrainTrialRow>
          key={`stage-${stageCode}-${run.run_id}`}
          columns={columns}
          rows={stageTrials}
          rowKey={(t) => String(t.trial_no)}
          selectedRowKey={
            block?.winner_trial_no !== null && block?.winner_trial_no !== undefined
              ? String(block.winner_trial_no)
              : null
          }
          paginated
          defaultRowsPerPage={25}
          rowsPerPageOptions={[25, 50, 100]}
          maxHeight={420}
          cellPx={0.75}
        />
      )}
    </StepPanel>
  );
}

/** Stage C's blocks in one line — its amplification levels and what each
 *  block cost. A run recorded while the stage was an exhaustive grid
 *  (before every dim became a rule) names the grid's points instead (the
 *  report's `today_*` keys are the persisted names of the three continuous
 *  kernels' coordinates). */
function gridFace(block: TrainStageBlock): string {
  const grid = block.grid;
  if (!grid) return "–";
  const blocks = (grid.blocks ?? []).map((b) => `${b.name} ${b.n_evals}`).join(" · ");
  if (isGridScaling(block)) {
    return `${(grid.amplify_levels ?? []).length} amplification levels × ${grid.today_points ?? 0} continuous-kernel points `
      + `(${(grid.today_kernels ?? []).join(" / ") || "none with source data"}) — ${blocks}`;
  }
  return `${(grid.amplify_levels ?? []).length} amplification levels · ${blocks || "no block recorded"}`;
}

/** Stage C's continuous-dims verdict in one line (the report's persisted
 *  `continuous` key — `today` on a run recorded while the stage was a
 *  grid): the trainer's own words while every dim is inert, else the live
 *  dims. */
function continuousFace(block: TrainStageBlock): string {
  const verdict = continuousVerdict(block);
  if (verdict) return verdict;
  const kernel = block.kernel ? parseKernel(block.kernel) : null;
  const live = activeContinuousDims(kernel);
  return live.length > 0 ? `live — ${live.map((d) => `${d.name} ${fmtLevel(d.weight)}`).join(" · ")}` : "live";
}

/** Legacy step 2 · Sweep — every evaluated candidate, in trial order, graded
 *  on the training span by Calmar. */
function SweepDetail({
  run,
  trials,
  families,
  incumbent,
}: {
  run: TrainRunRow;
  trials: TrainTrialRow[];
  families: readonly string[];
  incumbent: ReadonlyMap<number, { best: number; isBest: boolean }>;
}) {
  const sweep = useMemo(() => trials.filter((t) => t.trial_no > 1), [trials]);
  const columns = useMemo(
    () => sweepColumns(families, incumbent, run.winner_trial_no ?? null),
    [families, incumbent, run.winner_trial_no],
  );
  return (
    <StepPanel
      title={`Evaluated kernels (${sweep.length})`}
      caption={
        <>
          Every kernel candidate the coordinate sweep evaluated, in trial order (the two
          baselines are the Baselines step&apos;s). Each sweep holds every weight fixed while one
          weight moves through its levels; a strictly better Calmar commits. The loss is
          piecewise constant in the weights and not monotone along a coordinate, so the sweep
          runs several passes — a later pass re-tries a weight in the context the committed
          moves built (Loss lower is better; “Best so far” is the running minimum).{" "}
          The winner&apos;s test grade is the Grade step&apos;s.
        </>
      }
    >
      <ExpandedTable<TrainTrialRow>
        key={`sweep-${run.run_id}`}
        columns={columns}
        rows={sweep}
        rowKey={(t) => String(t.trial_no)}
        selectedRowKey={run.winner_trial_no !== null ? String(run.winner_trial_no) : null}
        paginated
        defaultRowsPerPage={25}
        rowsPerPageOptions={[25, 50, 100]}
        maxHeight={480}
        cellPx={0.75}
        emptyState={
          <Alert severity="info">
            {run.status === "running"
              ? "The sweep's candidates are written when the run finishes."
              : "No sweep candidates — the seed was already the sweep-local optimum."}
          </Alert>
        }
      />
    </StepPanel>
  );
}

/** Grade (legacy step 3 · staged step 6) — the winner's test Calmar grade. A WALK-FORWARD
 *  run (report.walkforward, 2026-12-16): the grade is the stitched test blocks' — then the
 *  folds table (TrainLogsWalkForward: the plan's chips, one row per fold, the incremental
 *  tally). SIMPLIFIED (2026-12-17, user-directed "in grading, simplify the evaluation
 *  table"): the grade shows its core faces only — the training window's dates, the α
 *  Calmar, return, max DD, the alpha/beta faces, trades — the annualized faces stay on
 *  the strip's Grade tile, the official risk + the full trained-vs-baseline comparison
 *  on the Gate step's table. */
function GradeDetail({ run }: { run: TrainRunRow }) {
  const grade = run.test_metrics;
  const full = run.report?.full_series ?? null;
  const walk = run.report?.walkforward ?? null;
  const plan = walk?.plan ?? null;
  const lastEnd = plan?.test_ends?.length
    ? plan.test_ends[plan.test_ends.length - 1]
    : null;
  // The TRAINING WINDOW's dates (2026-12-17, user-directed "show what
  // start and end date of training"): under the walk-forward the last
  // fold's own window (its kernel is the one that ships), under the
  // split the report's train_span record.
  const lastFold = walk?.folds?.length ? walk.folds[walk.folds.length - 1] : null;
  const trainWindow = lastFold?.train_start
    ? `${lastFold.train_start} → ${lastFold.trained_through ?? ""}`
    : (run.report?.train_span
      ? `${run.report.train_span.start} → ${run.report.train_span.end}`
      : null);
  return (
    <StepPanel
      title={walk
        ? "Test grade — the stitched walk (α vs β)"
        : "Test grade — the winner"}
      caption={walk
        ? (trainWindow ? `training ${trainWindow} · ` : "")
          + `test blocks ${plan?.first_test ?? "—"} → ${lastEnd ?? "—"}`
          + " · the grade is the α Calmar: alpha (the book less the market chords — the buy-and-hold gap each block) over the real drawdown"
        : (
          <>
            The sweep&apos;s winner is graded ONCE on the test span — a later part of the
            history the sweep never used — by Calmar (total return ÷ worst peak-to-trough loss);
            the official risk score is the gate&apos;s tiebreak. Hard rule: the worst loss must
            stay under 25%.
          </>
        )}
    >
      {!run.winner_kernel ? (
        <Alert severity="info">No winner recorded for this run — nothing to grade.</Alert>
      ) : run.status === "running" ? (
        <Alert severity="info">The winner is graded when the sweep finishes.</Alert>
      ) : !grade ? (
        <Alert severity="info">No test grade recorded.</Alert>
      ) : (
        <>
          <Box sx={{ width: "fit-content", maxWidth: "100%" }}>
            <KeyValueTable
              rows={[
                // The TRAINING WINDOW (2026-12-17): what the shipped
                // kernel fitted on — the walk's last fold, or the
                // split's train_span.
                ...(trainWindow ? [{ label: "Training window", value: trainWindow }] : []),
                { label: "Calmar", value: fmtNum(grade.calmar) },
                { label: "Return", value: fmtPct(grade.total_return) },
                { label: "Max DD", value: `${fmtPct(grade.max_dd_pct)} (rule ≤ 25%)` },
                { label: "Trades", value: String(grade.n_decisions) },
                // The ALPHA/BETA faces (the alpha/beta grading; absent
                // before): the grade's pnl less the market chords'.
                ...(grade.alpha_pnl !== undefined
                  ? [
                    { label: "Alpha PnL (vs market)", value: fmtNum(grade.alpha_pnl ?? 0) },
                    { label: "Beta PnL (market chords)", value: fmtNum(grade.beta_pnl ?? 0) },
                  ]
                  : []),
              ]}
            />
          </Box>
          {full?.winner && (
            <Typography variant="caption" color="text.secondary" component="div">
              {`Full series (report only): return ${fmtPct(full.winner.total_return)}`
                + ` · Calmar ${fmtNum(full.winner.calmar)} · max DD ${fmtPct(full.winner.max_dd_pct)}`
                + ` · official risk ${fmtNum(full.winner.risk_score, 2)}`
                + (full.winner.ann_return !== undefined
                  ? ` · ann. ${fmtPct(full.winner.ann_return)} (page) / ${fmtPct(full.winner.ann_return_capital ?? 0)} (capital)`
                  : "")}
            </Typography>
          )}
          {walk && <WalkForwardFolds walk={walk} />}
        </>
      )}
    </StepPanel>
  );
}

/** Gate (legacy step 4 · staged step 7) — trained vs the gate-only baseline on the untouched test
 *  span, the only ship decision. The comparison table is followed by the
 *  block-bootstrap uncertainty table (the CI layer the ship rule reads)
 *  and the report-only diagnostics (PBO / DSR). A WALK-FORWARD run: the comparison table is
 *  the DECAY-WEIGHTED walk (report.gate), a second table the test blocks alone — the
 *  unweighted test segment the CI reads. */
function GateDetail({ run }: { run: TrainRunRow }) {
  const gate = run.report?.gate ?? null;
  const fullSeries = run.report?.full_series ?? null;
  const u = gate?.uncertainty ?? null;
  const diag = run.report?.diagnostics ?? null;
  const walk = run.report?.walkforward ?? null;
  const shares = walk?.weight_shares ?? null;
  return (
    <StepPanel
      title={walk
        ? "Gate — stitched walk vs gate-only baseline (α vs β, decay-weighted)"
        : "Gate — trained vs gate-only baseline (untouched test span)"}
      caption={walk
        ? `${walk.plan?.n_folds ?? "—"} blocks · half-life ${walk.cfg?.half_life_rows ?? "none"} rows`
          + (shares ? ` · weight: training ${fmtPct(shares.training, 1)} / test blocks ${fmtPct(shares.test, 1)}` : "")
          + " · the CI binds on α annualized — the winner's book less the market chords vs buy-and-hold"
        : (
          <>
            Both kernel sets are graded once more on the untouched test span — the last
            part of the history, which no step before this one has read. The verdict is the strict
            win (Calmar loss, then official risk) that the block-bootstrap supports — the stationary
            Δ annualized return&apos;s 95% CI must sit above 0. ADVISORY since 2026-12-16 (user-directed
            &quot;ship on every training&quot;): the kernels ship on every completed study and the verdict
            rides as evidence — runs recorded before the change kept the current config on a FAIL.
          </>
        )}
    >
      {!run.winner_kernel ? (
        <Alert severity="info">No winner recorded for this run — no gate to run.</Alert>
      ) : run.status === "running" ? (
        <Alert severity="info">The gate grades the winner and the baseline when the sweep finishes.</Alert>
      ) : !gate ? (
        <Alert severity="info">
          The gate did not run — the test span was switched off (--test-frac 0, study mode); the
          winner then ships ungated.
        </Alert>
      ) : (
        <>
          <Box sx={{ width: "fit-content", maxWidth: "100%" }}>
            <ExpandedTable<GateMetricRow>
              key={`gate-${run.run_id}`}
              columns={gateColumns}
              rows={gateRows(gate, walk != null)}
              rowKey={(r) => r.metric}
              cellPx={0.75}
            />
          </Box>
          {walk?.test_segment?.winner && (
            <Box sx={{ mt: 1, width: "fit-content", maxWidth: "100%" }}>
              <Typography variant="caption" color="text.secondary" component="div">
                Test blocks alone (unweighted — the CI&apos;s basis)
              </Typography>
              <ExpandedTable<GateMetricRow>
                key={`gate-test-${run.run_id}`}
                columns={gateColumns}
                rows={gateRows({
                  passed: gate.passed,
                  winner: walk.test_segment.winner,
                  baseline: walk.test_segment.baseline ?? null,
                })}
                rowKey={(r) => `test-${r.metric}`}
                cellPx={0.75}
              />
            </Box>
          )}
          {u && !u.skipped_reason && (
            <Box sx={{ mt: 1.5, width: "fit-content", maxWidth: "100%" }}>
              <ExpandedTable<UncertaintyRow>
                key={`gate-u-${run.run_id}`}
                columns={uncertaintyColumns}
                rows={uncertaintyRows(u)}
                rowKey={(r) => r.metric}
                cellPx={0.75}
              />
            </Box>
          )}
          {u?.skipped_reason && (
            <Alert severity="info" sx={{ mt: 1 }}>
              {`Bootstrap uncertainty not computed — ${u.skipped_reason}; the gate fell back to the point rule.`}
            </Alert>
          )}
          {u && !u.skipped_reason && (
            <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 0.5 }}>
              {uncertaintyCaption(u)}
            </Typography>
          )}
          {diag && (
            <Typography variant="caption" color="text.secondary" component="div">
              {diagnosticsCaption(diag)}
            </Typography>
          )}
          {fullSeries && (
            <Typography variant="caption" color="text.secondary" component="div">
              {`Full-series report: winner return ${fmtPct(fullSeries.winner?.total_return)}`
                + ` · Calmar ${fmtNum(fullSeries.winner?.calmar)} · max DD ${fmtPct(fullSeries.winner?.max_dd_pct)}`
                + ` · baseline return ${fmtPct(fullSeries.baseline?.total_return)}`
                + ` · Calmar ${fmtNum(fullSeries.baseline?.calmar)}`}
            </Typography>
          )}
        </>
      )}
    </StepPanel>
  );
}

/** One comparison row of the gate table. */
interface GateMetricRow {
  metric: string;
  trained: string;
  baseline: string;
}

function bundleMetric(b: CalmarBundle | null | undefined, pick: (x: CalmarBundle) => string): string {
  return b ? pick(b) : "–";
}

function gateRows(gate: GateBlock, alphaGrading = false): GateMetricRow[] {
  const w = gate.winner;
  const b = gate.baseline;
  return [
    // The alpha/beta grading (2026-12-16): the walk gate's Calmar grades
    // the ALPHA pnl (the book less the market chords) — label says so;
    // every other table's Calmar is the raw reading.
    { metric: alphaGrading && w?.alpha_pnl !== undefined ? "α Calmar (vs market)" : "Calmar",
      trained: bundleMetric(w, (x) => fmtNum(x.calmar)),
      baseline: bundleMetric(b, (x) => fmtNum(x.calmar)) },
    { metric: "Max DD", trained: bundleMetric(w, (x) => fmtPct(x.max_dd_pct)), baseline: bundleMetric(b, (x) => fmtPct(x.max_dd_pct)) },
    { metric: "Return", trained: bundleMetric(w, (x) => fmtPct(x.total_return)), baseline: bundleMetric(b, (x) => fmtPct(x.total_return)) },
    {
      metric: "Official risk",
      trained: bundleMetric(w, (x) => fmtNum(x.risk_score, 2)),
      baseline: bundleMetric(b, (x) => fmtNum(x.risk_score, 2)),
    },
    // The annualized faces (2026-12-15): the page's definition beside
    // the return on peak capital — the two readings the gate's CI sits
    // between. Rows recorded before the faces carry neither.
    ...(w?.ann_return !== undefined || w?.ann_return_capital !== undefined
      ? [
        {
          metric: "Ann. return (page)",
          trained: bundleMetric(w, (x) => fmtPct(x.ann_return ?? 0)),
          baseline: bundleMetric(b, (x) => fmtPct(x.ann_return ?? 0)),
        },
        {
          metric: "Ann. return (capital)",
          trained: bundleMetric(w, (x) => fmtPct(x.ann_return_capital ?? 0)),
          baseline: bundleMetric(b, (x) => fmtPct(x.ann_return_capital ?? 0)),
        },
      ]
      : []),
    // The ALPHA/BETA faces (the alpha/beta grading; absent before):
    // alpha = the strategy's pnl less the market chords' (the extra
    // profit from trading the fluctuation), beta = the chords' own.
    ...(w?.alpha_pnl !== undefined
      ? [
        {
          metric: "Alpha PnL (vs market)",
          trained: bundleMetric(w, (x) => fmtNum(x.alpha_pnl ?? 0)),
          baseline: bundleMetric(b, (x) => fmtNum(x.alpha_pnl ?? 0)),
        },
        {
          metric: "Beta PnL (market chords)",
          trained: bundleMetric(w, (x) => fmtNum(x.beta_pnl ?? 0)),
          baseline: bundleMetric(b, (x) => fmtNum(x.beta_pnl ?? 0)),
        },
        {
          metric: "α ann. return (capital)",
          trained: bundleMetric(w, (x) => fmtPct(x.alpha_ann_return_capital ?? 0)),
          baseline: bundleMetric(b, (x) => fmtPct(x.alpha_ann_return_capital ?? 0)),
        },
      ]
      : []),
  ];
}

const gateColumns: ExpandedTableColumn<GateMetricRow>[] = [
  {
    key: "metric",
    label: "Metric",
    width: 150,
    render: (r) => (
      <Typography component="span" sx={{ fontWeight: 600 }}>
        {r.metric}
      </Typography>
    ),
  },
  {
    key: "trained",
    label: "Trained (winner)",
    align: "right",
    render: (r) => (
      <Typography component="span" sx={{ fontFamily: "monospace", fontWeight: 700, color: "primary.main" }}>
        {r.trained}
      </Typography>
    ),
  },
  {
    key: "baseline",
    label: "Gate-only baseline",
    align: "right",
    render: (r) => (
      <Typography component="span" sx={{ fontFamily: "monospace" }}>
        {r.baseline}
      </Typography>
    ),
  },
];

/** The Δ metrics of the uncertainty table: [key, label, percent format]. */
const UNCERTAINTY_METRICS: ReadonlyArray<readonly [string, string, boolean]> = [
  ["delta_cum_return", "Δ Cumulative return", true],
  ["delta_annualized", "Δ Annualized return", true],
  ["delta_drawdown", "Δ Drawdown (neg = shallower)", true],
  ["delta_calmar", "Δ Calmar", false],
];

/** The ALPHA series' own metrics (the alpha/beta grading — the winner's
 *  test book less the market chords, CI'd against ZERO: does the trading
 *  beat buy-and-hold; absent on runs recorded before it). */
const ALPHA_UNCERTAINTY_METRICS: ReadonlyArray<readonly [string, string, boolean]> = [
  ["alpha_cum_return", "α Cumulative return (vs buy-and-hold)", true],
  ["alpha_annualized", "α Annualized return (vs buy-and-hold)", true],
  ["alpha_calmar", "α Calmar (vs buy-and-hold)", false],
];

function fmtDelta(v: number | null | undefined, pct: boolean): string {
  return v === null || v === undefined ? "–" : pct ? fmtPct(v) : fmtNum(v);
}

function fmtCi(r: DeltaCiRow | undefined, pct: boolean): string {
  if (!r) return "–";
  return `[${fmtDelta(r.ci_low, pct)}, ${fmtDelta(r.ci_high, pct)}]`;
}

/** One row of the uncertainty table (per Δ metric). */
interface UncertaintyRow {
  metric: string;
  point: string;
  ciStat: string;
  ciMbb: string;
  pBetter: string;
  defined: string;
}

function uncertaintyRows(u: GateUncertainty): UncertaintyRow[] {
  // The α rows ride the same tables when the run carries them (the
  // alpha/beta grading era — the gate binds on α annualized then).
  const metrics = u.stationary?.alpha_annualized
    ? [...UNCERTAINTY_METRICS, ...ALPHA_UNCERTAINTY_METRICS]
    : UNCERTAINTY_METRICS;
  return metrics.map(([key, label, pct]) => {
    const s = u.stationary?.[key];
    const m = u.moving_block?.[key];
    return {
      metric: label,
      point: fmtDelta(s?.point, pct),
      ciStat: fmtCi(s, pct),
      ciMbb: fmtCi(m, pct),
      pBetter: s?.p_better === null || s?.p_better === undefined ? "–" : fmtPct(s.p_better),
      defined: s?.valid_frac === null || s?.valid_frac === undefined ? "–" : fmtPct(s.valid_frac),
    };
  });
}

const uncertaintyColumns: ExpandedTableColumn<UncertaintyRow>[] = [
  {
    key: "metric",
    label: "Differential",
    width: 210,
    render: (r) => (
      <Typography component="span" sx={{ fontWeight: 600 }}>
        {r.metric}
      </Typography>
    ),
  },
  {
    key: "point",
    label: "Δ point",
    align: "right",
    render: (r) => (
      <Typography component="span" sx={{ fontFamily: "monospace", fontWeight: 700, color: "primary.main" }}>
        {r.point}
      </Typography>
    ),
  },
  {
    key: "ciStat",
    label: "Stationary 95% CI",
    align: "right",
    render: (r) => (
      <Typography component="span" sx={{ fontFamily: "monospace" }}>
        {r.ciStat}
      </Typography>
    ),
  },
  {
    key: "ciMbb",
    label: "Moving-block 95% CI",
    align: "right",
    render: (r) => (
      <Typography component="span" sx={{ fontFamily: "monospace" }}>
        {r.ciMbb}
      </Typography>
    ),
  },
  {
    key: "pBetter",
    label: "P(trained better)",
    align: "right",
    render: (r) => (
      <Typography component="span" sx={{ fontFamily: "monospace" }}>
        {r.pBetter}
      </Typography>
    ),
  },
  {
    key: "defined",
    label: "Defined",
    align: "right",
    render: (r) => (
      <Typography component="span" sx={{ fontFamily: "monospace" }}>
        {r.defined}
      </Typography>
    ),
  },
];

/** The uncertainty table's caption: the block-length sensitivity rows +
 *  the run's bootstrap inputs. */
function uncertaintyCaption(u: GateUncertainty): string {
  const parts = [
    `Block bootstrap on dates: ${u.reps} replicates · mean block L=${u.block}`
      + ` · ${u.level * 100}% CI · ${u.days} gate-span days · seed ${u.seed}`,
  ];
  const sens = u.sensitivity ?? {};
  const alphaEra = u.stationary?.alpha_annualized != null;
  const sensParts = Object.entries(sens).map(([k, table]) => {
    const row = table?.delta_annualized;
    return `${k.replace("stationary_", "L=")}: [${fmtDelta(row?.ci_low, true)}, ${fmtDelta(row?.ci_high, true)}]`;
  });
  if (sensParts.length) {
    parts.push(`Δ annualized CI sensitivity — ${sensParts.join(" · ")}`);
  }
  if (alphaEra) {
    const alphaSens = Object.entries(sens).map(([k, table]) => {
      const row = table?.alpha_annualized;
      return `${k.replace("stationary_", "L=")}: [${fmtDelta(row?.ci_low, true)}, ${fmtDelta(row?.ci_high, true)}]`;
    });
    if (alphaSens.length) {
      parts.push(`α annualized CI sensitivity — ${alphaSens.join(" · ")}`);
    }
  }
  if (u.seconds != null) parts.push(`computed in ${u.seconds}s`);
  return parts.join(" · ")
    + (alphaEra
      ? " — the gate binds on the stationary α annualized CI (the strategy vs buy-and-hold); the Δ rows are the vs-naive evidence."
      : " — the gate binds on the stationary Δ annualized CI.");
}

/** The report-only diagnostics caption (PBO / DSR / Bonferroni). */
function diagnosticsCaption(d: TrainDiagnostics): string {
  const pbo = d.pbo;
  const pboText = pbo?.skipped
    ? `PBO skipped (${pbo.skipped})`
    : pbo?.value != null
      ? `PBO ${pbo.value} over ${pbo.n_trials ?? "–"} trials × ${pbo.n_combos ?? "–"} splits`
      : null;
  const dsr = d.dsr;
  const dsrText = dsr?.skipped
    ? `DSR skipped (${dsr.skipped})`
    : dsr?.dsr != null
      ? `DSR ${dsr.dsr} (SR ${fmtNum(dsr.sr_winner_annualized)} ann. vs benchmark ${fmtNum(dsr.sr_benchmark_daily)} daily, ${dsr.n_trials ?? "–"} trials)`
      : null;
  const bonf = d.bonferroni;
  const bonfText = bonf
    ? `gate Δ p ${bonf.p_raw} → Bonferroni ${bonf.p_adj} (×${bonf.n_trials} trials)`
    : null;
  const parts = [pboText, dsrText, bonfText].filter(Boolean) as string[];
  return parts.length
    ? `Report-only diagnostics — ${parts.join(" · ")}. Neither value changes a ship decision.`
    : "";
}

/** The selected step's detail panel — the strip's click lands here.
 *  An oracle-trainer run routes to its own four panels (TrainLogsOracle);
 *  staged steps route to their Stage panels; legacy ids (a pre-staged
 *  run's four steps) keep the flat panels; Grade and Gate are shared by
 *  every strip shape (each one's last two tiles). */
function StepDetail({
  step,
  run,
  trials,
  families,
  incumbent,
  secType,
}: {
  step: TrainingStepId;
  run: TrainRunRow;
  trials: TrainTrialRow[];
  families: readonly string[];
  incumbent: ReadonlyMap<number, { best: number; isBest: boolean }>;
  secType: StrategySecType;
}) {
  if (isOracleRun(run)) {
    return <OracleStepDetail step={step} run={run} trials={trials} />;
  }
  const stageKey = stageOfStep(step);
  if (stageKey) {
    return <StageDetail stageKey={stageKey} run={run} trials={trials} families={families} secType={secType} />;
  }
  if (step === LEGACY_STEP_IDS[1]) {
    return <SweepDetail run={run} trials={trials} families={families} incumbent={incumbent} />;
  }
  // Grade and Ship gate are the last two tiles of every strip shape.
  const ownSteps = stepIdsOf(run);
  if (step === ownSteps[ownSteps.length - 2]) {
    return <GradeDetail run={run} />;
  }
  if (step === ownSteps[ownSteps.length - 1]) {
    return <GateDetail run={run} />;
  }
  return <BaselinesDetail run={run} trials={trials} />;
}

export function TrainLogsDialog(props: TrainLogsDialogProps) {
  const { open, onClose, code, secType, strategyName } = props;
  // The ORACLE mode's key ("oracle", run-identity suffix ignored) — its
  // runs come from the oracle's own trainer.
  const oracle = strategyName.replace(/_ft\d+$/, "") === ORACLE_ALGO;
  const [data, setData] = useState<TrainInfoResponse | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const [selectedStep, setSelectedStep] = useState<TrainingStepId>(STEP_BASELINES);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // The dialog component stays MOUNTED while closed (only its Paper
  // hides) — clear the per-run selection on close so reopening for a
  // different strategy_name never shows the previous run.
  useEffect(() => {
    if (!open) {
      setRunId(null);
      setSelectedStep(STEP_BASELINES);
    }
  }, [open]);

  // A scope change while mounted (code / strategy_name) invalidates the
  // selected run_id too — a stale id from the previous scope makes the
  // trials fetch return THAT run's rows.
  useEffect(() => {
    setRunId(null);
    setSelectedStep(STEP_BASELINES);
  }, [code, secType, strategyName]);

  // A run switch resets the selected step too — the strip shapes have
  // different step ids (staged six / staged seven vs legacy four), so a
  // step picked on one run would orphan its detail panel on the other.
  useEffect(() => {
    setSelectedStep(STEP_BASELINES);
  }, [runId]);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchTrainInfo(code, secType, strategyName, runId)
      .then((res) => {
        if (!cancelled) setData(res);
      })
      .catch((e) => {
        if (!cancelled) setError(String(e instanceof Error ? e.message : e));
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, code, secType, strategyName, runId]);

  const run = useMemo(
    () => data?.runs.find((r) => r.run_id === (runId ?? data.trials_run_id)) ?? null,
    [data, runId],
  );
  /** The selected run's evaluated kernels (the payload carries ONE run's). */
  const trials = useMemo(
    () => (run && data?.trials_run_id === run.run_id ? data.trials : []),
    [data, run],
  );
  const families = useMemo(
    () => Object.keys(trials[0]?.kernel.gate ?? {}),
    [trials],
  );
  /** Running-best map — makes the sweep's progress visible against the
   *  piecewise-constant raw losses. */
  const incumbent = useMemo(() => {
    const map = new Map<number, { best: number; isBest: boolean }>();
    let best = Number.POSITIVE_INFINITY;
    for (const t of trials) {
      const isBest = t.search_loss < best;
      if (isBest) best = t.search_loss;
      map.set(t.trial_no, { best, isBest });
    }
    return map;
  }, [trials]);

  // The strip hands the tile's step tag back as a plain string (the
  // shared StepStrip's contract) — narrow before it becomes state.
  const handleStepSelect = useCallback((step: string) => {
    if (isTrainingStepId(step)) setSelectedStep(step);
  }, []);

  return (
    <Dialog open={open} onClose={onClose} maxWidth="xl" fullWidth>
      {/* a 16-family strategy name is one unbreakable ~130-char token —
          without the wrap it ran off the right edge and dragged the whole
          dialog into a horizontal scroll (seen on the walk-forward run) */}
      <DialogTitle sx={{ pb: 1, overflowWrap: "anywhere" }}>
        Training Logs · {secType} {code} · {strategyName}
      </DialogTitle>
      <DialogContent dividers>
        {loading && (
          <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
            <CircularProgress size={28} />
          </Box>
        )}
        {error && <Alert severity="error">{error}</Alert>}
        {!loading && !error && data && data.runs.length === 0 && (
          <Alert severity="info">
            {oracle
              ? "No training runs recorded yet — click Train Model to replay every oracle model for the highest PNL / return."
              : "No training runs recorded yet — click Train Model to search the kernels."}
          </Alert>
        )}
        {!loading && !error && data && data.runs.length > 0 && (
          <Stack spacing={1.5}>
            <Stack direction="row" spacing={2} alignItems="center" flexWrap="wrap">
              <TextField
                select
                size="small"
                label="Run"
                sx={{ minWidth: 360 }}
                value={runId ?? data.trials_run_id ?? ""}
                onChange={(e) => setRunId(Number(e.target.value))}
              >
                {data.runs.map((r) => (
                  <MenuItem key={r.run_id} value={r.run_id}>
                    {`#${r.run_id} · ${fmtTime(r.started_at)} · ${runLabel(r)} · ${r.status}`}
                  </MenuItem>
                ))}
              </TextField>
              {run && <Chip size="small" color={statusColor(run.status)} label={run.status} />}
              {run?.winner_kernel && (
                <Tooltip
                  title={isOracleRun(run)
                    ? `The grid's winner: trial #${run.winner_trial_no ?? "–"} (${oracleKnobs(readOracleModel(run.winner_kernel))}). It ships only if it beats the production default on the untouched test span; the default itself winning writes nothing.`
                    : `The sweep's winner: ${run.winner_trial_no !== null ? `trial #${run.winner_trial_no}` : "–"}. It ships only if it beats the gate-only baseline on ${run.report?.walkforward ? "the stitched walk-forward test book (decay-weighted, the bootstrap CI over the test blocks)" : "the untouched test span"}.`}
                >
                  <Chip size="small" color="primary" label={`winner #${run.winner_trial_no ?? "–"}`} />
                </Tooltip>
              )}
              {run && (
                <Typography variant="caption" color="text.secondary">
                  started {fmtTime(run.started_at)} · finished {fmtTime(run.finished_at)}
                  {run.winner_kernel && (
                    ` · ${run.n_trials} evaluated`
                    + ` · ${run.space_size !== null ? run.space_size.toLocaleString("en-US") : "–"} in the space`
                  )}
                </Typography>
              )}
            </Stack>

            {run?.error_text && <Alert severity="error">Run failed: {run.error_text}</Alert>}

            {run && isEarlierOracleRun(run) && (
              <Alert severity="info">
                Run #{run.run_id} was recorded by the EARLIER oracle trainer (the {run.n_trials}-point
                fixed-lot grade-curve grid graded by Calmar, before the compounding swing account of
                2026-12-15) — kept as history: the strip and the step panels below are that run&apos;s
                Calmar record. Train Model records the swing-account trainer&apos;s own run.
              </Alert>
            )}

            {run && !run.winner_kernel && run.status !== "failed" && (
              <Alert severity="info">
                Run #{run.run_id} was recorded before the kernel trainer (2026-12-12) — a legacy
                weight-matrix run. Its header is kept; only the kernel trainer&apos;s runs list
                their evaluated kernels.
              </Alert>
            )}

            <TrainingSteps
              run={run ?? undefined}
              trials={trials}
              selectedStep={selectedStep}
              onStepSelect={handleStepSelect}
            />

            {run && (
              <StepDetail
                step={selectedStep}
                run={run}
                trials={trials}
                families={families}
                incumbent={incumbent}
                secType={secType}
              />
            )}
          </Stack>
        )}
      </DialogContent>
    </Dialog>
  );
}
