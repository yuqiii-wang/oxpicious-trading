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
 *     the hierarchical search's seven steps:
 *       1 · Baselines — the gate-only naive vs the full-naive kernel;
 *       2 · Stage A · Families — the gate weights' sweep (history off),
 *           the family selection;
 *       3 · Stage B · History — the history weights' sweep at the frozen
 *           gate, the temporal structure;
 *       4 · Stage C · Amplify — the amplification's calibration grid;
 *       5 · Stage D · Today — the three today kernels' weights on the
 *           frozen Stage-C structure (2026-12-13; a run recorded before
 *           it carries no today block — the panel says so);
 *       6 · Grade — the winner's out-of-sample Calmar grade (+ risk);
 *       7 · Ship gate — trained vs the gate-only baseline on the
 *           untouched OOS span, the only ship decision.
 *     Pre-staged runs render the legacy flat sweep's four steps
 *     (Baselines / Sweep / Grade / Gate) unchanged.
 *
 * Runs recorded before the kernel trainer (2026-12-12) keep their header
 * (a legacy row's matrix JSON stays in winner_kernel) but list no kernel
 * trials — the panels say so when one is selected.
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
import KeyValueTable from "@/shared/components/key-value-table";
import {
  fetchTrainInfo,
  type CalmarBundle,
  type DeltaCiRow,
  type GateBlock,
  type GateUncertainty,
  type TrainDiagnostics,
  type TrainInfoResponse,
  type TrainRunRow,
  type TrainTrialRow,
} from "@/lib/api-client";
import { fmtDateTimeShanghai } from "@/shared/datetime";
import type { StrategySecType } from "@shared/types";
import {
  LEGACY_STEP_IDS,
  TRAINING_STEP_IDS,
  TrainingSteps,
  type TrainingStepId,
} from "./TrainRunReport";
import {
  TODAY_KERNEL_ORDER,
  activeLagKernels,
  fmtLevel,
  fmtNum,
  fmtPct,
  gateWeightsOf,
  isNeutralKernel,
  isStagedRun,
  parseKernel,
  todayWeightOf,
} from "./kernels";

export interface TrainLogsDialogProps {
  open: boolean;
  onClose: () => void;
  code: string;
  secType: StrategySecType;
  strategyName: string;
}

const KERNEL_GROUP = "Kernels — weight per family";
/** Stage D's own coordinates: the today kernels are not families, so they
 *  head their own column group. */
const TODAY_GROUP = "Kernels — today (confidence scalers)";
const SEARCH_GROUP = "Sweep — in-sample · Calmar";

const SEARCH_LOSS_INFO =
  "The loss the coordinate sweep minimized on the in-sample span. A DD-feasible candidate → −Calmar (lower is better). " +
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

/** Run-selector label — what the run ACTUALLY executed. */
function runLabel(r: TrainRunRow): string {
  const kernel = r.winner_kernel ? parseKernel(r.winner_kernel) : null;
  return kernel && !isNeutralKernel(kernel)
    ? `${r.n_trials} evaluated · trained`
    : r.winner_kernel
      ? `${r.n_trials} evaluated · neutral retained`
      : "recorded before the kernel trainer";
}

/** The strip hands the tile tag back as a plain string — narrow it to the
 *  known steps (staged seven / legacy four) before it becomes the selection
 *  state. */
function isTrainingStepId(step: string): step is TrainingStepId {
  return (TRAINING_STEP_IDS as readonly string[]).includes(step)
    || (LEGACY_STEP_IDS as readonly string[]).includes(step);
}

type RuleKind = "ok" | "violated" | "no trades";

function ruleKind(t: TrainTrialRow): RuleKind {
  if (t.no_trades) return "no trades";
  return t.constraint_ok ? "ok" : "violated";
}

function RuleChip({ kind }: { kind: RuleKind }) {
  return (
    <Chip
      size="small"
      variant="outlined"
      color={kind === "ok" ? "success" : kind === "violated" ? "warning" : "default"}
      label={kind}
      sx={{ height: 18, "& .MuiChip-label": { px: 0.5, fontSize: 10 } }}
    />
  );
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

/** The kernel weight columns — gate + each active lag kernel, one column
 *  per family (grouped). `group` names the layered header the columns sit
 *  under (default: the per-family group's `label` sub-header); Stage D
 *  reuses the builder for the three today kernels under their own group. */
function weightColumns(
  families: readonly string[],
  lagOf: (t: TrainTrialRow) => Record<string, number>,
  label: string,
  group: string = `${KERNEL_GROUP} · ${label}`,
): ExpandedTableColumn<TrainTrialRow>[] {
  return families.map((family) => ({
    key: `w:${label}:${family}`,
    label: family,
    group,
    align: "right" as const,
    width: 52,
    render: (t: TrainTrialRow) => {
      const w = lagOf(t)[family] ?? 0;
      return (
        <Typography
          component="span"
          sx={{
            fontFamily: "monospace",
            fontWeight: 700,
            color: w === 0 ? "text.disabled" : "primary.main",
          }}
        >
          {w.toFixed(1)}
        </Typography>
      );
    },
  }));
}

/** Step 1+2 · Baselines + Sweep — every evaluated candidate, in trial
 *  order, graded in-sample by Calmar. Trials 0-1 are the baselines.
 *  `today` adds the three today kernels' weight columns (Stage D's own
 *  coordinates, between the amplification and the sweep grades). */
function sweepColumns(
  families: readonly string[],
  incumbent: ReadonlyMap<number, { best: number; isBest: boolean }>,
  winnerTrialNo: number | null,
  { today = false }: { today?: boolean } = {},
): ExpandedTableColumn<TrainTrialRow>[] {
  const lagWeights = (t: TrainTrialRow): Record<string, number> => {
    const kernel = parseKernel(t.kernel);
    if (!kernel) return {};
    // The lags are near-shared (free arrangement diverges) — show the
    // first active lag's weights (the table's kernelCell has the rest).
    const k = activeLagKernels(kernel)[0];
    return k?.weights ?? {};
  };
  const todayWeights = (t: TrainTrialRow): Record<string, number> => {
    const kernel = parseKernel(t.kernel);
    return Object.fromEntries(
      TODAY_KERNEL_ORDER.map((name) => [name, todayWeightOf(kernel, name)]),
    );
  };
  const amp = (t: TrainTrialRow): string => {
    const kernel = parseKernel(t.kernel);
    return kernel ? fmtLevel(kernel.amplify) : "–";
  };
  return [
    trialColumn(winnerTrialNo),
    ...weightColumns(families, (t) => {
      const kernel = parseKernel(t.kernel);
      return kernel ? gateWeightsOf(kernel, families) : {};
    }, "gate"),
    ...weightColumns(families, lagWeights, "lag"),
    {
      key: "amp",
      label: "amp",
      group: KERNEL_GROUP,
      align: "right",
      width: 40,
      render: (t) => amp(t),
    },
    ...(today
      ? weightColumns(TODAY_KERNEL_ORDER, todayWeights, "today", TODAY_GROUP)
      : []),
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
//  The per-step detail panels (the selected step's own view)
// ---------------------------------------------------------------------------

/** One step panel's chrome: title, gray caption, content. */
function StepPanel({
  title,
  caption,
  children,
}: {
  title: string;
  caption: ReactNode;
  children: ReactNode;
}) {
  return (
    <Stack spacing={0.75}>
      <Typography variant="subtitle2">{title}</Typography>
      <Typography variant="caption" color="text.secondary" component="div">
        {caption}
      </Typography>
      {children}
    </Stack>
  );
}

/** Step 1 · Baselines — the two reference kernel sets and their in-sample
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
          Two reference sets are graded first on the in-sample span: the gate-only naive kernel
          (the production default — today&apos;s equal-weight blend, no temporal memory) and the
          full-naive kernel (every lag weight 1.0, amplification 1 — the unshaped temporal sum).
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
              : "full-naive kernel (all lag weights 1)",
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

/** One hierarchy stage's tile key → (report block key, trial stage code). */
const STAGE_PANELS = [
  { id: TRAINING_STEP_IDS[1], key: "gate" as const, code: 1, letter: "A" },
  { id: TRAINING_STEP_IDS[2], key: "history" as const, code: 2, letter: "B" },
  { id: TRAINING_STEP_IDS[3], key: "amplify" as const, code: 3, letter: "C" },
  { id: TRAINING_STEP_IDS[4], key: "today" as const, code: 4, letter: "D" },
];

type StageKey = "gate" | "history" | "amplify" | "today";

/** Steps 2-5 · Stage A / B / C / D — the stage's summary (its report
 *  block) and the trials IT evaluated, in trial order, with the
 *  stage-local best-so-far. Stage D's table adds the today kernels' weight
 *  columns (its own coordinates). */
function StageDetail({
  stageKey,
  stageCode,
  letter,
  run,
  trials,
  families,
}: {
  stageKey: StageKey;
  stageCode: number;
  letter: string;
  run: TrainRunRow;
  trials: TrainTrialRow[];
  families: readonly string[];
}) {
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
  const columns = useMemo(
    () => sweepColumns(families, incumbent, block?.winner_trial_no ?? null, {
      today: stageKey === "today",
    }),
    [families, incumbent, block?.winner_trial_no, stageKey],
  );
  const stageCaptions: Record<StageKey, string> = {
    gate: "Stage A — FAMILY SELECTION: coordinate sweeps over the gate weights alone (0 / 0.5 / 1 / 2) with the history completely OFF. The gate is optimized first and alone so it establishes the underlying signal quality — the history kernels cannot compensate for a weak gate here. A family zeroed here is out of the blend.",
    history: "Stage B — TEMPORAL STRUCTURE: the Stage-A gate is frozen and each (lag, family) history weight sweeps 0 / 0.5 / 1 / 2. Seeded from the better of the Stage-A winner and that gate with the naive history on. No improvement → the history stays OFF (no additional value demonstrated).",
    amplify: "Stage C — AMPLIFICATION: gate + history frozen, the factor sweeps its calibration grid 0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2. Optimized last — the right range depends on the confidence distribution the first two stages produce.",
    today: "Stage D — TODAY KERNELS: the Stage-C decision structure (gate, history, amplification) is frozen and the three today kernels' weights sweep 0 / 0.5 / 1 / 2 — valuation (cheap scales the BUY up and the SELL down, dear the other way), risk (high risk scales the BUY down and the SELL up) and position (an empty book encourages the BUY, a full one the SELL — the strategy's own rolling holding). They only SCALE the confidence the frozen kernels produced — the gate alone decides whether a signal fires, and a fired signal is kept within [threshold, 100] on its side: they never fire an action, never cancel one, never flip a side and never feed a history kernel. Seeded from the Stage-C winner with the today kernels inert; no improvement → they stay inert.",
  };
  const caption = stageCaptions[stageKey];
  // A completed run without a today block was recorded before Stage D.
  const noBlock = stageKey === "today" && run.status !== "running"
    ? "No Stage D block — this run was recorded before the today kernels (2026-12-13); they were not searched."
    : run.status === "running"
      ? "The stage's summary is written when the run finishes."
      : "No stage block recorded.";
  return (
    <StepPanel
      // The stored block's title already names its stage ("Stage D — …");
      // the letter prefix stands in only before a block exists.
      title={block
        ? `${block.title} (${stageTrials.length} trials)`
        : `Stage ${letter} — ${stageKey} (${stageTrials.length} trials)`}
      caption={caption}
    >
      {block ? (
        <Box sx={{ width: "fit-content", maxWidth: "100%" }}>
          <KeyValueTable
            rows={[
              { label: "Seed", value: block.seed },
              ...(block.skipped
                ? [{ label: "Skipped", value: block.skipped }]
                : [
                    { label: "Evaluated", value: String(block.n_evals ?? 0) },
                    { label: "Committed moves", value: String(block.n_committed ?? 0) },
                    {
                      label: "Stage winner",
                      value: block.winner_trial_no !== null && block.winner_trial_no !== undefined
                        ? `trial #${block.winner_trial_no} · loss ${fmtNum(block.search_loss, 3)}`
                        : "–",
                    },
                  ]),
            ]}
          />
        </Box>
      ) : (
        <Alert severity="info">{noBlock}</Alert>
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

/** Legacy step 2 · Sweep — every evaluated candidate, in trial order, graded
 *  in-sample by Calmar. */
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
          The winner&apos;s out-of-sample grade is the Grade step&apos;s.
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

/** Grade (legacy step 3 · staged step 6) — the winner's out-of-sample Calmar grade (+ the
 *  official risk score). */
function GradeDetail({ run }: { run: TrainRunRow }) {
  const grade = run.oos_metrics;
  const full = run.report?.full_series ?? null;
  return (
    <StepPanel
      title="Out-of-sample grade — the winner"
      caption={
        <>
          The sweep&apos;s winner is graded ONCE on the out-of-sample span — a later part of the
          history the sweep never used — by Calmar (total return ÷ worst peak-to-trough loss);
          the official risk score is the gate&apos;s tiebreak. Hard rule: the worst loss must
          stay under 25%.
        </>
      }
    >
      {!run.winner_kernel ? (
        <Alert severity="info">No winner recorded for this run — nothing to grade.</Alert>
      ) : run.status === "running" ? (
        <Alert severity="info">The winner is graded when the sweep finishes.</Alert>
      ) : !grade ? (
        <Alert severity="info">No out-of-sample grade recorded.</Alert>
      ) : (
        <>
          <Box sx={{ width: "fit-content", maxWidth: "100%" }}>
            <KeyValueTable
              rows={[
                { label: "Calmar", value: fmtNum(grade.calmar) },
                { label: "Return", value: fmtPct(grade.total_return) },
                { label: "Max DD", value: `${fmtPct(grade.max_dd_pct)} (rule ≤ 25%)` },
                { label: "Official risk", value: fmtNum(grade.risk_score, 2) },
                { label: "Trades", value: String(grade.n_decisions) },
              ]}
            />
          </Box>
          {full?.winner && (
            <Typography variant="caption" color="text.secondary" component="div">
              {`Full series (report only): return ${fmtPct(full.winner.total_return)}`
                + ` · Calmar ${fmtNum(full.winner.calmar)} · max DD ${fmtPct(full.winner.max_dd_pct)}`
                + ` · official risk ${fmtNum(full.winner.risk_score, 2)}`}
            </Typography>
          )}
        </>
      )}
    </StepPanel>
  );
}

/** Gate (legacy step 4 · staged step 7) — trained vs the gate-only baseline on the untouched OOS
 *  span, the only ship decision. The comparison table is followed by the
 *  block-bootstrap uncertainty table (the CI layer the ship rule reads)
 *  and the report-only diagnostics (PBO / DSR). */
function GateDetail({ run }: { run: TrainRunRow }) {
  const gate = run.report?.gate ?? null;
  const fullSeries = run.report?.full_series ?? null;
  const u = gate?.uncertainty ?? null;
  const diag = run.report?.diagnostics ?? null;
  return (
    <StepPanel
      title="Gate — trained vs gate-only baseline (untouched OOS span)"
      caption={
        <>
          Both kernel sets are graded once more on the untouched out-of-sample span — the last
          part of the history, which no step before this one has read. The trained kernels ship
          only on a strict win (Calmar loss, then official risk) that the block-bootstrap
          supports — the stationary Δ annualized return's 95% CI must sit above 0; a tie, a loss
          or a CI-spanning win writes nothing and the portfolio keeps its current config (the
          neutral kernel, or whatever an earlier training shipped).
        </>
      }
    >
      {!run.winner_kernel ? (
        <Alert severity="info">No winner recorded for this run — no gate to run.</Alert>
      ) : run.status === "running" ? (
        <Alert severity="info">The gate grades the winner and the baseline when the sweep finishes.</Alert>
      ) : !gate ? (
        <Alert severity="info">
          The gate did not run — the OOS span was switched off (--oos-frac 0, study mode); the
          winner then ships ungated.
        </Alert>
      ) : (
        <>
          <Box sx={{ width: "fit-content", maxWidth: "100%" }}>
            <ExpandedTable<GateMetricRow>
              key={`gate-${run.run_id}`}
              columns={gateColumns}
              rows={gateRows(gate)}
              rowKey={(r) => r.metric}
              cellPx={0.75}
            />
          </Box>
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

function gateRows(gate: GateBlock): GateMetricRow[] {
  const w = gate.winner;
  const b = gate.baseline;
  return [
    { metric: "Calmar", trained: bundleMetric(w, (x) => fmtNum(x.calmar)), baseline: bundleMetric(b, (x) => fmtNum(x.calmar)) },
    { metric: "Max DD", trained: bundleMetric(w, (x) => fmtPct(x.max_dd_pct)), baseline: bundleMetric(b, (x) => fmtPct(x.max_dd_pct)) },
    { metric: "Return", trained: bundleMetric(w, (x) => fmtPct(x.total_return)), baseline: bundleMetric(b, (x) => fmtPct(x.total_return)) },
    {
      metric: "Official risk",
      trained: bundleMetric(w, (x) => fmtNum(x.risk_score, 2)),
      baseline: bundleMetric(b, (x) => fmtNum(x.risk_score, 2)),
    },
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
  return UNCERTAINTY_METRICS.map(([key, label, pct]) => {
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
  const sensParts = Object.entries(sens).map(([k, table]) => {
    const row = table?.delta_annualized;
    return `${k.replace("stationary_", "L=")}: [${fmtDelta(row?.ci_low, true)}, ${fmtDelta(row?.ci_high, true)}]`;
  });
  if (sensParts.length) {
    parts.push(`Δ annualized CI sensitivity — ${sensParts.join(" · ")}`);
  }
  if (u.seconds != null) parts.push(`computed in ${u.seconds}s`);
  return parts.join(" · ") + " — the gate binds on the stationary Δ annualized CI.";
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
 *  Staged steps route to their Stage panels (A / B / C / D); legacy ids (a
 *  pre-staged run's four steps) keep the flat panels; Grade and Gate are
 *  shared by both strip shapes (the staged 6th / 7th tiles, the legacy
 *  3rd / 4th). */
function StepDetail({
  step,
  run,
  trials,
  families,
  incumbent,
}: {
  step: TrainingStepId;
  run: TrainRunRow;
  trials: TrainTrialRow[];
  families: readonly string[];
  incumbent: ReadonlyMap<number, { best: number; isBest: boolean }>;
}) {
  const stagePanel = STAGE_PANELS.find((p) => p.id === step);
  if (stagePanel) {
    return (
      <StageDetail
        stageKey={stagePanel.key}
        stageCode={stagePanel.code}
        letter={stagePanel.letter}
        run={run}
        trials={trials}
        families={families}
      />
    );
  }
  if (step === LEGACY_STEP_IDS[1]) {
    return <SweepDetail run={run} trials={trials} families={families} incumbent={incumbent} />;
  }
  if (step === LEGACY_STEP_IDS[2] || step === TRAINING_STEP_IDS[5]) {
    return <GradeDetail run={run} />;
  }
  if (step === LEGACY_STEP_IDS[3] || step === TRAINING_STEP_IDS[6]) {
    return <GateDetail run={run} />;
  }
  return <BaselinesDetail run={run} trials={trials} />;
}

export function TrainLogsDialog(props: TrainLogsDialogProps) {
  const { open, onClose, code, secType, strategyName } = props;
  const [data, setData] = useState<TrainInfoResponse | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const [selectedStep, setSelectedStep] = useState<TrainingStepId>(TRAINING_STEP_IDS[0]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // The dialog component stays MOUNTED while closed (only its Paper
  // hides) — clear the per-run selection on close so reopening for a
  // different strategy_name never shows the previous run.
  useEffect(() => {
    if (!open) {
      setRunId(null);
      setSelectedStep(TRAINING_STEP_IDS[0]);
    }
  }, [open]);

  // A scope change while mounted (code / strategy_name) invalidates the
  // selected run_id too — a stale id from the previous scope makes the
  // trials fetch return THAT run's rows.
  useEffect(() => {
    setRunId(null);
    setSelectedStep(TRAINING_STEP_IDS[0]);
  }, [code, secType, strategyName]);

  // A run switch resets the selected step too — the two strip shapes
  // have different step ids (staged seven vs legacy four), so a step
  // picked on one run would orphan its detail panel on the other.
  useEffect(() => {
    setSelectedStep(TRAINING_STEP_IDS[0]);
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
      <DialogTitle sx={{ pb: 1 }}>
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
            No training runs recorded yet — click Train Model to search the kernels.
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
                  title={`The sweep's winner: ${run.winner_trial_no !== null ? `trial #${run.winner_trial_no}` : "–"}. It ships only if it beats the gate-only baseline on the untouched OOS span.`}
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
              />
            )}
          </Stack>
        )}
      </DialogContent>
    </Dialog>
  );
}
