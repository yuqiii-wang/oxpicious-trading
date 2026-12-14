/**
 * TrainRunReport — one training run's report as the shared TRAINING STEPS
 * strip (Model Configs shows the latest run's, Training Logs the selected
 * run's), each tile carrying that step's outcome, plus the gate verdict.
 *
 * Two strip shapes, picked per run:
 *   - STAGED (statics.method === "hierarchical", 2026-12-12): seven tiles,
 *     Baselines → Stage A · Families → Stage B · History → Stage C ·
 *     Amplify → Stage D · Today → Grade → Ship gate — the hierarchical
 *     staged search's order (the gate establishes signal quality, the
 *     history must demonstrate additional value at the frozen gate, the
 *     amplification is calibrated last, the today kernels scale that
 *     frozen structure — Stage D since 2026-12-13; a run recorded before
 *     it carries no today block and its tile says so).
 *   - LEGACY (runs recorded before the staged search): the flat sweep's
 *     four tiles, Baselines → Sweep → Grade → Gate — rendered unchanged.
 *
 * Reads the run header (training_runs) and, when given, its evaluated
 * kernels (training_trials) — both from GET /singleton/train-info, written
 * by the kernel trainer's training_store.py:
 *   search_metrics  the winner's in-sample Calmar bundle
 *   oos_metrics     the winner's out-of-sample Calmar bundle (+ risk)
 *   report.stages   the per-stage blocks (seed / evals / committed moves)
 *   report.gate     the winner vs the GATE-ONLY baseline on the untouched
 *                   OOS span (the only ship decision).
 *
 * Without a run (a config never trained under the kernel trainer) the
 * strip still renders: the staged steps with their explanations and
 * "not run yet" — the method is shown where the user decides whether to
 * click Train Model.
 */
import { Box, Chip, Typography } from "@mui/material";
import type { GateBlock, TrainRunRow, TrainTrialRow } from "@/lib/api-client";
import { fmtDateTimeShanghai } from "@/shared/datetime";
import StepStrip, { type StepTile } from "@/shared/components/step-strip/StepStrip";
import {
  TRAINING_STEP_INFO,
  activeTodayKernels,
  fmtKernel,
  fmtNum,
  fmtPct,
  fmtToday,
  isNeutralKernel,
  isStagedRun,
  parseKernel,
} from "./kernels";

const NOT_RUN = "not run yet";

/** The staged steps' tile tags, in order — the click keys of the clickable
 *  strip (Training Logs selects its per-step detail panel by them). */
export const TRAINING_STEP_IDS = [
  "1 · Baselines",
  "2 · Stage A · Families",
  "3 · Stage B · History",
  "4 · Stage C · Amplify",
  "5 · Stage D · Today",
  "6 · Grade",
  "7 · Ship gate",
] as const;

/** The pre-staged runs' tile tags (the flat sweep's four steps). */
export const LEGACY_STEP_IDS = [
  "1 · Baselines",
  "2 · Sweep",
  "3 · Grade",
  "4 · Gate",
] as const;

export type TrainingStepId = (typeof TRAINING_STEP_IDS)[number]
  | (typeof LEGACY_STEP_IDS)[number];

/** The staged steps' tiles of one run (or of no run). */
function buildStagedTiles(
  run: TrainRunRow | null,
  trials: readonly TrainTrialRow[],
): StepTile[] {
  if (run === null) {
    return [
      { step: TRAINING_STEP_IDS[0], link: "in-sample · Calmar", headline: NOT_RUN,
        detail: ["gate-only naive vs full-naive kernel"], info: TRAINING_STEP_INFO.baselines },
      { step: TRAINING_STEP_IDS[1], link: "gate weights sweep · history off", headline: NOT_RUN,
        detail: ["which families carry independent information"], info: TRAINING_STEP_INFO.stageGate },
      { step: TRAINING_STEP_IDS[2], link: "history weights · gate frozen", headline: NOT_RUN,
        detail: ["does history demonstrate additional value"], info: TRAINING_STEP_INFO.stageHistory },
      { step: TRAINING_STEP_IDS[3], link: "amplification · rest frozen", headline: NOT_RUN,
        detail: ["calibrated last — 0 · 0.25 · 0.5 · 0.75 · 1 · 1.5 · 2"], info: TRAINING_STEP_INFO.stageAmplify },
      { step: TRAINING_STEP_IDS[4], link: "today kernels · rest frozen", headline: NOT_RUN,
        detail: ["valuation / risk / position scale the confidence — never fire, never cancel, never flip a side"],
        info: TRAINING_STEP_INFO.stageToday },
      { step: TRAINING_STEP_IDS[5], link: "out-of-sample · Calmar", headline: NOT_RUN,
        detail: ["rule: max drawdown ≤ 25%"], info: TRAINING_STEP_INFO.grade },
      { step: TRAINING_STEP_IDS[6], link: "untouched OOS span", headline: NOT_RUN,
        detail: ["trained vs gate-only baseline"], info: TRAINING_STEP_INFO.shipGate },
    ];
  }

  const grade = run.oos_metrics;
  const gate = run.report?.gate ?? null;
  const stages = run.report?.stages ?? null;
  const running = run.status === "running";

  const nEvaluated = run.n_trials;

  /** One stage tile's headline from its report block. */
  const stageHeadline = (
    key: "gate" | "history" | "amplify" | "today",
    fallback: string,
  ): string => {
    const s = stages?.[key];
    if (running && !s) return "running…";
    if (!s) return fallback;
    if (s.skipped) return `skipped — ${s.skipped}`;
    return `${s.n_evals ?? 0} evaluated · ${s.n_committed ?? 0} committed`;
  };

  // Stage D: what it committed on the frozen Stage-C kernels. A run
  // recorded before the stage carries no block (the tile says so).
  const todayStage = stages?.today ?? null;
  const todayKernel = todayStage?.kernel ? parseKernel(todayStage.kernel) : null;
  const todayLive = todayKernel ? activeTodayKernels(todayKernel) : [];
  const todayDetail = !todayStage
    ? "valuation / risk / position scale the confidence — never fire, never cancel, never flip a side"
    : todayStage.skipped
      ? "no source curve on the study's frames — the Stage-C winner stands"
      : todayLive.length > 0
        ? `committed today{${fmtToday(todayKernel)}}`
        : "none committed — the today kernels stay inert (0)";

  return [
    {
      step: TRAINING_STEP_IDS[0],
      link: "in-sample · Calmar",
      headline: running
        ? "running…"
        : trials.length >= 2
          ? `Stage A seed = gate-only naive (loss ${fmtNum(trials[0].search_loss)})`
          : `${nEvaluated} evaluated`,
      detail: [
        "gate-only naive (the production default, seeds Stage A) vs full-naive kernel",
        "the reference the staged search has to beat",
      ],
      info: TRAINING_STEP_INFO.baselines,
    },
    {
      step: TRAINING_STEP_IDS[1],
      link: "gate weights sweep · history off",
      headline: stageHeadline("gate", "n/a"),
      detail: [
        "one family weight moves through 0 / 0.5 / 1 / 2; a strictly better loss commits",
        "which families carry independent information at t",
      ],
      info: TRAINING_STEP_INFO.stageGate,
    },
    {
      step: TRAINING_STEP_IDS[2],
      link: "history weights · gate frozen",
      headline: stageHeadline("history", "n/a"),
      detail: [
        "each (lag, family) weight tries 0 / 0.5 / 1 / 2 at the frozen gate",
        "no improvement → the history stays off (no additional value)",
      ],
      info: TRAINING_STEP_INFO.stageHistory,
    },
    {
      step: TRAINING_STEP_IDS[3],
      link: "amplification · rest frozen",
      headline: stageHeadline("amplify", "n/a"),
      detail: [
        "the factor sweeps 0 / 0.25 / 0.5 / 0.75 / 1 / 1.5 / 2",
        "calibrated last — against the confidence distribution",
      ],
      info: TRAINING_STEP_INFO.stageAmplify,
    },
    {
      step: TRAINING_STEP_IDS[4],
      link: "today kernels · rest frozen",
      headline: stageHeadline("today", "predates Stage D"),
      detail: [
        "valuation / risk / position weights try 0 / 0.5 / 1 / 2 on the frozen Stage-C kernels",
        todayDetail,
      ],
      info: TRAINING_STEP_INFO.stageToday,
    },
    {
      step: TRAINING_STEP_IDS[5],
      link: "out-of-sample · Calmar",
      headline: running
        ? "pending"
        : grade
          ? `Calmar ${fmtNum(grade.calmar)} · DD ${fmtPct(grade.max_dd_pct)}`
          : "n/a",
      detail: [
        grade
          ? `return ${fmtPct(grade.total_return)} · ${grade.n_decisions} trades`
          : "n/a",
        grade
          ? `official risk ${fmtNum(grade.risk_score, 2)} · rule: DD ≤ 25%`
          : "n/a",
      ],
      info: TRAINING_STEP_INFO.grade,
    },
    {
      step: TRAINING_STEP_IDS[6],
      link: "untouched OOS span",
      headline: running
        ? "pending"
        : gate
          ? `trained ${fmtNum(gate.winner?.calmar)} vs baseline ${fmtNum(gate.baseline?.calmar)}`
          : "not run",
      detail: [
        gate
          ? `max DD ${fmtPct(gate.winner?.max_dd_pct)} vs ${fmtPct(gate.baseline?.max_dd_pct)}`
          : "n/a",
        gate
          ? `official risk ${fmtNum(gate.winner?.risk_score, 2)} vs ${fmtNum(gate.baseline?.risk_score, 2)}`
          : "the OOS span was switched off (--oos-frac 0)",
        ...gateUncertaintyLines(gate),
        ...gateDiagnosticsLines(run),
      ],
      info: TRAINING_STEP_INFO.shipGate,
    },
  ];
}

/** The ship gate's CI-support lines (the block-bootstrap uncertainty
 *  bundle): the binding stationary Δ annualized CI + the P(trained
 *  better). Empty on runs recorded before the layer (or a skipped
 *  computation — that case rides one explanatory line). */
function gateUncertaintyLines(gate: GateBlock | null): string[] {
  const u = gate?.uncertainty;
  if (!u) return [];
  if (u.skipped_reason) {
    return [`bootstrap skipped (${u.skipped_reason}) — point rule stood alone`];
  }
  const row = u.stationary?.delta_annualized;
  if (!row || row.ci_low === null || row.ci_high === null) return [];
  const support = row.ci_low > 0 ? "CI support" : "CI UNSUPPORTED";
  return [
    `Δret ${Math.round(u.level * 100)}% CI [${fmtPct(row.ci_low)}, ${fmtPct(row.ci_high)}] · ${support}`,
    `P(trained better) ${fmtPct(row.p_better ?? 0)}`,
  ];
}

/** The report-only diagnostics lines (CSCV PBO + Deflated Sharpe). */
function gateDiagnosticsLines(run: TrainRunRow): string[] {
  const d = run.report?.diagnostics;
  if (!d) return [];
  const parts: string[] = [];
  if (d.pbo?.value != null) parts.push(`PBO ${d.pbo.value}`);
  if (d.dsr?.dsr != null) parts.push(`DSR ${d.dsr.dsr}`);
  return parts.length ? [`${parts.join(" · ")} (report only)`] : [];
}

/** The legacy (pre-staged) steps' tiles — the flat sweep's four steps,
 *  rendered exactly as before the staged search landed. */
function buildLegacyTiles(
  run: TrainRunRow | null,
  trials: readonly TrainTrialRow[],
): StepTile[] {
  if (run === null) {
    return [
      { step: LEGACY_STEP_IDS[0], link: "in-sample · Calmar", headline: NOT_RUN,
        detail: ["gate-only naive vs full-naive kernel"], info: TRAINING_STEP_INFO.baselines },
      { step: LEGACY_STEP_IDS[1], link: "coordinate sweeps", headline: NOT_RUN,
        detail: ["one weight moves, the rest held fixed"], info: TRAINING_STEP_INFO.sweep },
      { step: LEGACY_STEP_IDS[2], link: "out-of-sample · Calmar", headline: NOT_RUN,
        detail: ["rule: max drawdown ≤ 25%"], info: TRAINING_STEP_INFO.grade },
      { step: LEGACY_STEP_IDS[3], link: "untouched OOS span", headline: NOT_RUN,
        detail: ["trained vs gate-only baseline"], info: TRAINING_STEP_INFO.shipGate },
    ];
  }

  const grade = run.oos_metrics;
  const gate = run.report?.gate ?? null;
  const running = run.status === "running";

  // Baselines + sweep — from the trial rows (the first two trials are the
  // gate-only naive and full-naive baselines; the rest are the sweep's
  // candidates).
  const feasible = trials.filter((t) => !t.no_trades && t.constraint_ok);
  const bestCalmar = feasible.length > 0
    ? Math.max(...feasible.map((t) => t.search_metrics.calmar))
    : null;
  const nEvaluated = run.n_trials;

  return [
    {
      step: LEGACY_STEP_IDS[0],
      link: "in-sample · Calmar",
      headline: running
        ? "running…"
        : trials.length >= 2
          ? `seed = the better baseline (loss ${fmtNum(Math.min(trials[0].search_loss, trials[1].search_loss))})`
          : `${nEvaluated} evaluated`,
      detail: [
        "gate-only naive (the production default) vs full-naive kernel",
        "the better one seeds the sweep",
      ],
      info: TRAINING_STEP_INFO.baselines,
    },
    {
      step: LEGACY_STEP_IDS[1],
      link: "coordinate sweeps",
      headline: running
        ? "running…"
        : bestCalmar !== null
          ? `${nEvaluated} evaluated · best Calmar ${fmtNum(bestCalmar)}`
          : `${nEvaluated} evaluated · none traded`,
      detail: [
        "one kernel weight moves per evaluation; a strictly better loss commits",
        "several passes — a later pass re-tries a weight in the new context",
      ],
      info: TRAINING_STEP_INFO.sweep,
    },
    {
      step: LEGACY_STEP_IDS[2],
      link: "out-of-sample · Calmar",
      headline: running
        ? "pending"
        : grade
          ? `Calmar ${fmtNum(grade.calmar)} · DD ${fmtPct(grade.max_dd_pct)}`
          : "n/a",
      detail: [
        grade
          ? `return ${fmtPct(grade.total_return)} · ${grade.n_decisions} trades`
          : "n/a",
        grade
          ? `official risk ${fmtNum(grade.risk_score, 2)} · rule: DD ≤ 25%`
          : "n/a",
      ],
      info: TRAINING_STEP_INFO.grade,
    },
    {
      step: LEGACY_STEP_IDS[3],
      link: "untouched OOS span",
      headline: running
        ? "pending"
        : gate
          ? `trained ${fmtNum(gate.winner?.calmar)} vs baseline ${fmtNum(gate.baseline?.calmar)}`
          : "not run",
      detail: [
        gate
          ? `max DD ${fmtPct(gate.winner?.max_dd_pct)} vs ${fmtPct(gate.baseline?.max_dd_pct)}`
          : "n/a",
        gate
          ? `official risk ${fmtNum(gate.winner?.risk_score, 2)} vs ${fmtNum(gate.baseline?.risk_score, 2)}`
          : "the OOS span was switched off (--oos-frac 0)",
      ],
      info: TRAINING_STEP_INFO.shipGate,
    },
  ];
}

/** The latest / selected run's steps + the gate verdict (the ship
 *  decision: did the trained kernels beat the gate-only baseline on the
 *  untouched OOS span?). Staged runs render the seven-step strip, pre-staged
 *  runs the legacy four-step one. Pass the run's own evaluated kernels as
 *  `trials`. Pass `selectedStep` + `onStepSelect` to make the tiles
 *  clickable (the Training Logs' per-step detail) — omitted, the strip
 *  stays static. */
export function TrainingSteps({
  run,
  trials = [],
  selectedStep,
  onStepSelect,
}: {
  run?: TrainRunRow;
  trials?: readonly TrainTrialRow[];
  selectedStep?: string;
  onStepSelect?: (step: TrainingStepId) => void;
}) {
  // A run that failed carries no outcome (the logs dialog shows its error);
  // a pre-kernel header has no kernel to report.
  const kernelRun = run && run.winner_kernel ? run : undefined;
  const shown = kernelRun && kernelRun.status !== "failed" ? kernelRun : null;
  const gate = shown?.report?.gate ?? null;
  const winnerKernel = shown?.winner_kernel ? parseKernel(shown.winner_kernel) : null;
  const staged = shown ? isStagedRun(shown) : true;

  return (
    <Box>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap", mb: 0.75 }}>
        <Typography variant="subtitle2">Training steps</Typography>
        <Typography variant="caption" color="text.secondary">
          {shown
            ? `run #${shown.run_id} · ${shown.started_at ? fmtDateTimeShanghai(shown.started_at) : "?"} · ${shown.status}`
            : kernelRun
              ? `run #${kernelRun.run_id} failed`
              : "not run yet for this config"}
        </Typography>
        {gate && (
          <Chip
            size="small"
            color={gate.passed ? "success" : "warning"}
            label={gate.passed
              ? "TRAINED KERNELS SHIPPED"
              : "CURRENT CONFIG RETAINED"}
          />
        )}
      </Box>
      <StepStrip
        tiles={staged ? buildStagedTiles(shown, shown ? trials : []) : buildLegacyTiles(shown, shown ? trials : [])}
        selectedStep={selectedStep}
        onStepSelect={onStepSelect}
      />
      {shown && winnerKernel && (
        <Typography
          variant="caption"
          component="div"
          color="text.secondary"
          sx={{ mt: 0.5, fontFamily: "monospace" }}
        >
          {`winner #${shown.winner_trial_no ?? "–"} · ${fmtKernel(winnerKernel)}`}
          {isNeutralKernel(winnerKernel) ? "  (= the neutral kernel)" : ""}
        </Typography>
      )}
    </Box>
  );
}
