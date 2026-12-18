/**
 * TrainRunReport — one training run's report as the shared TRAINING STEPS
 * strip (Model Configs shows the latest run's, Training Logs the selected
 * run's), each tile carrying that step's outcome, plus the gate verdict.
 *
 * Three strip shapes, picked per run:
 *   - STAGED (statics.method === "hierarchical"), the current six steps:
 *     Baselines → Stage A · Families → Stage B · History → Stage C ·
 *     Scaling → Grade → Ship gate — the hierarchical search's order (the
 *     gate establishes signal quality, the history — the descriptor
 *     tensor — must demonstrate additional value at the frozen gate, and
 *     every confidence scaler is set last by one Stage C since 2026-12-14:
 *     the amplification grid, the continuous DIMS' sweeps — every dim a
 *     rule — and the amplification again; runs recorded earlier that day
 *     ran an exhaustive grid over the three whole kernels instead).
 *   - STAGED BEFORE THE MERGE (recorded 2026-12-12..14): the same with
 *     the scalers as two stages — Stage C · Amplify → Stage D · Today —
 *     seven tiles. The run's own `statics.stages` names the stages it
 *     executed; a staged run without that list is one of these.
 *   - LEGACY (runs recorded before the staged search): the flat sweep's
 *     four tiles, Baselines → Sweep → Grade → Gate — rendered unchanged.
 *   - ORACLE (a run the SWING-ACCOUNT oracle trainer recorded,
 *     `_oracle.train`, since 2026-12-15 — `statics.method` "exhaustive"
 *     with the era stamp `statics.params_version`; or `mode="oracle"`
 *     before any run): the same four tags carrying the ACCOUNT's reading
 *     — the production default (the compounding swing account) → every
 *     model of the closed space replayed once → Grade → Gate vs the
 *     default. Nothing is learned: the oracle's pivots and their grades
 *     are static, so the trainer searches for the HIGHEST PNL / return
 *     (the median per-code annualized return of the model's account)
 *     under a 25% account drawdown guard. A run of the EARLIER oracle
 *     trainer (2026-12-14, the 192-point grade-curve grid under Calmar —
 *     the same method tag, no stamp) keeps the legacy tiles as its
 *     Calmar record; only the ship chip's words change.
 *
 * Reads the run header (training_runs) and, when given, its evaluated
 * kernels (training_trials) — both from GET /singleton/train-info, written
 * by the kernel trainer's training_store.py:
 *   search_metrics  the winner's training Calmar bundle
 *   test_metrics    the winner's test Calmar bundle (+ risk)
 *   report.stages   the per-stage blocks (seed / evals / committed moves)
 *   report.gate     the winner vs the GATE-ONLY baseline on the untouched
 *                   test span (the only ship decision).
 * An oracle run's ledger carries the model block in the "kernel" cell and
 * the account's numbers in the bundle's keys (oracleModel.ts mirrors
 * them).
 *
 * Without a run (a config never trained under the kernel trainer) the
 * strip still renders: the staged steps with their explanations and
 * "not run yet" — the method is shown where the user decides whether to
 * click Train Model.
 */
import { Box, Chip, Typography } from "@mui/material";
import type {
  CalmarBundle,
  GateBlock,
  TrainRunRow,
  TrainStageBlock,
  TrainTrialRow,
  WalkForwardBlock,
} from "@/lib/api-client";
import { fmtDateTimeShanghai } from "@/shared/datetime";
import StepStrip, { type StepTile } from "@/shared/components/step-strip/StepStrip";
import {
  TRAINING_STEP_INFO,
  activeContinuousDims,
  fmtContinuous,
  fmtKernel,
  fmtLevel,
  fmtNum,
  fmtPct,
  continuousVerdict,
  historySpaceOf,
  isFourStepGate,
  isGridScaling,
  isNeutralKernel,
  isStagedRun,
  parseKernel,
} from "@/shared/components/kernel-weights/kernels";
import {
  ORACLE_STEP_INFO,
  isDefaultModel,
  isEarlierOracleRun,
  isOracleRun,
  oracleGridSpend,
  oracleKnobs,
  oracleTrialKnobs,
  readOracleModel,
} from "./oracleModel";
import {
  LEGACY_STEP_IDS,
  stagedStageKeys,
  stagedStepIds,
  type StageKey,
  type TrainingStepId,
} from "./trainingSteps";

const NOT_RUN = "not run yet";

/** A popover whose heading is the tile's own step tag — one description
 *  then serves every strip shape. */
function stepInfo(step: string, info: { readonly description: string }): StepTile["info"] {
  return { title: step, description: info.description };
}

/** What each stage takes → produces (the tile's link line). */
const STAGE_LINK: Record<StageKey, string> = {
  gate: "gate weights sweep · history off",
  history: "history tensor · gate frozen",
  amplify: "amplification · rest frozen",
  today: "continuous kernels · rest frozen",
  scaling: "amplify + continuous dims · rest frozen",
};

const STAGE_INFO: Record<StageKey, { readonly description: string }> = {
  gate: TRAINING_STEP_INFO.stageGate,
  history: TRAINING_STEP_INFO.stageHistory,
  amplify: TRAINING_STEP_INFO.stageAmplify,
  today: TRAINING_STEP_INFO.stageToday,
  scaling: TRAINING_STEP_INFO.stageScaling,
};

/** Each stage's two lines: what it does, and what it concludes when it
 *  commits nothing. */
const STAGE_LINE: Record<StageKey, readonly [string, string]> = {
  gate: [
    "one family weight moves through 0 / 0.25 · 0.5 · 0.75 · 1 · 1.25 · 1.5 · 1.75 · 2; a strictly better loss commits",
    "which families carry independent information at t",
  ],
  history: [
    "each cell of the 10 lag days × 3 descriptors (count / total / max) × buy / sell tries 0 / 0.5 / 1 / 2 at the frozen gate — 60 coordinates",
    "no improvement → the history stays off (no additional value)",
  ],
  amplify: [
    "the factor sweeps 0 / 0.25 · 0.5 · 0.75 · 1 · 1.5 · 2",
    "calibrated last — against the confidence distribution",
  ],
  today: [
    "valuation / risk / position weights try 0 / 0.5 / 1 / 2 on the frozen Stage-C kernels",
    "the continuous kernels scale the confidence — never fire, never cancel, never flip a side",
  ],
  scaling: [
    "amplify over its grid at the dims inert, then each continuous dim's weight through 0 / 0.5 / 1 / 2 (every dim a rule), then the amplification again",
    "the continuous dims scale the confidence — never fire, never cancel, never flip a side",
  ],
};

/** A Stage C recorded while the stage was an exhaustive grid (see
 *  kernels.isGridScaling): what its tile says instead of the current
 *  method. */
const GRID_SCALING_LINK = "amplification + continuous kernels · rest frozen";
const GRID_SCALING_LINE =
  "amplify 0 / 0.25 · 0.5 · 0.75 · 1 · 1.5 · 2, then every valuation × risk × position combination, then the amplification again — recorded while the stage was an exhaustive grid";

/** A Stage A recorded before the nine-step signal weights (see
 *  kernels.isFourStepGate): what its tile says instead of the current
 *  method. */
const FOUR_STEP_GATE_LINE =
  "one family weight moves through 0 / 0.5 / 1 / 2; a strictly better loss commits — recorded before the nine-step signal weights";

/** A stage tile's headline from its report block. */
function stageHeadline(
  key: StageKey,
  block: TrainStageBlock | null | undefined,
  run: TrainRunRow | null,
): string {
  if (block) {
    return block.skipped
      ? `skipped — ${block.skipped}`
      : `${block.n_evals ?? 0} evaluated · ${block.n_committed ?? 0} committed`;
  }
  if (!run) return NOT_RUN;
  // A completed run without the block was recorded before the stage.
  return run.status === "running" ? "running…" : key === "today" ? "predates Stage D" : "n/a";
}

/** A Stage B recorded on an earlier history space (see
 *  kernels.historySpaceOf): what its tile says instead of the current
 *  method. */
const PRE_MATRIX_HISTORY_LINK = "per-family history weights · gate frozen";
const PRE_MATRIX_HISTORY_LINE =
  "each (lag, family) weight tried 0 / 0.5 / 1 / 2 at the frozen gate — recorded before the day-potential matrix";
const MATRIX_HISTORY_LINK = "day-potential matrix · gate frozen";
const MATRIX_HISTORY_LINE =
  "each lag day's buy / sell weight tried 0 / 0.5 / 1 / 2 at the frozen gate — ten coordinates, the total-confidence reading on five lag days (recorded 2026-12-14, before the descriptor tensor)";
const TENSOR5_HISTORY_LINK = "five-descriptor history tensor · gate frozen";
const TENSOR5_HISTORY_LINE =
  "each cell of the 10 lag days × 5 descriptors × buy / sell tried 0 / 0.5 / 1 / 2 at the frozen gate — 100 coordinates (recorded 2026-12-15, before the search narrowed to count / total / max)";

/** A Stage B tile's link + first detail line for the history space its
 *  run swept. */
function historyTileLines(
  block: TrainStageBlock | null | undefined,
  trials: readonly TrainTrialRow[],
): { link: string; line: string } {
  const space = historySpaceOf(block, trials);
  if (space === "family") return { link: PRE_MATRIX_HISTORY_LINK, line: PRE_MATRIX_HISTORY_LINE };
  if (space === "matrix") return { link: MATRIX_HISTORY_LINK, line: MATRIX_HISTORY_LINE };
  if (space === "tensor5") return { link: TENSOR5_HISTORY_LINK, line: TENSOR5_HISTORY_LINE };
  return { link: STAGE_LINK.history, line: STAGE_LINE.history[0] };
}

/** A stage tile's conclusion from its report block — the two scaler
 *  stages name what they left live, the sweep stages keep their line. */
function stageOutcome(key: StageKey, block: TrainStageBlock): string {
  if (key !== "today" && key !== "scaling") return STAGE_LINE[key][1];
  const kernel = block.kernel ? parseKernel(block.kernel) : null;
  const live = kernel ? activeContinuousDims(kernel) : [];
  if (kernel && live.length > 0) {
    const committed = `committed continuous{${fmtContinuous(kernel)}}`;
    return key === "scaling" ? `amplify ${fmtLevel(kernel.amplify)} · ${committed}` : committed;
  }
  if (key === "today") return "none committed — the continuous kernels stay inert (0)";
  const amp = kernel ? `amplify ${fmtLevel(kernel.amplify)}` : "";
  // The dims sweep's own bookkeeping (a run recorded while the stage was
  // a grid has none — its `today` verdict reads the same way).
  const swept = block.continuous;
  const inert = swept && !swept.skipped
    ? `${swept.n_evals ?? 0} dim moves over ${swept.dims?.length ?? 0} dims, none beat all-inert`
    : continuousVerdict(block);
  return inert ? `${amp} · continuous inert — ${inert}` : amp;
}

/** The staged strip's tiles (or the method's, before any run): Baselines
 *  → the run's stages → Grade → Ship gate. A WALK-FORWARD run (its
 *  `report.walkforward`, 2026-12-16) keeps the six tiles: the Grade tile
 *  is the stitched test blocks, the Ship gate the decay-weighted walk —
 *  their links and popovers say so, and the walk's line rides both. */
function buildStagedTiles(
  run: TrainRunRow | null,
  trials: readonly TrainTrialRow[],
): StepTile[] {
  const stageKeys = stagedStageKeys(run);
  const ids = stagedStepIds(stageKeys);
  const stages = run?.report?.stages ?? null;
  const grade = run?.test_metrics ?? null;
  const gate = run?.report?.gate ?? null;
  const walk = run?.report?.walkforward ?? null;
  const running = run?.status === "running";

  const baselines: StepTile = {
    step: ids[0],
    link: "training · Calmar",
    headline: !run
      ? NOT_RUN
      : running
        ? "running…"
        : trials.length >= 2
          ? `Stage A seed = gate-only naive (loss ${fmtNum(trials[0].search_loss)})`
          : `${run.n_trials} evaluated`,
    detail: [
      run
        ? "gate-only naive (the production default, seeds Stage A) vs full-naive kernel"
        : "gate-only naive vs full-naive kernel",
      ...(run ? ["the reference the staged search has to beat"] : []),
    ],
    info: stepInfo(ids[0], TRAINING_STEP_INFO.baselines),
  };

  const stageTiles = stageKeys.map((key, i): StepTile => {
    const step = ids[i + 1];
    const block = stages?.[key];
    const outcome = !block
      ? (running ? "the stage's summary is written when the run finishes" : STAGE_LINE[key][1])
      : block.skipped
        ? `skipped — ${block.skipped}`
        : stageOutcome(key, block);
    // A Stage B names the history space its run swept (the descriptor
    // tensor since 2026-12-15; the day matrix, or a weight per (lag,
    // family), before); a Stage C recorded as an exhaustive grid, or a
    // Stage A on the four steps, keeps its own words.
    const history = key === "history" ? historyTileLines(block, trials) : null;
    const gridScaling = key === "scaling" && isGridScaling(block);
    const fourStep = key === "gate" && isFourStepGate(trials);
    return {
      step,
      link: history
        ? history.link
        : gridScaling ? GRID_SCALING_LINK : STAGE_LINK[key],
      headline: stageHeadline(key, block, run),
      detail: [
        history
          ? history.line
          : gridScaling ? GRID_SCALING_LINE
          : fourStep ? FOUR_STEP_GATE_LINE : STAGE_LINE[key][0],
        outcome,
      ],
      info: stepInfo(step, STAGE_INFO[key]),
    };
  });

  // The TRAINING WINDOW's dates (2026-12-17, user-directed "show what
  // start and end date of training"): the walk's last fold — its kernel
  // is the one that ships — or the split's train_span record. Runs
  // recorded before the start date existed show no line (their folds
  // table still shows the through date).
  const lastFold = walk?.folds?.length ? walk.folds[walk.folds.length - 1] : null;
  const trainWindow = lastFold?.train_start
    ? `${lastFold.train_start} → ${lastFold.trained_through ?? ""}`
    : (run?.report?.train_span
      ? `${run.report.train_span.start} → ${run.report.train_span.end}`
      : null);

  const gradeStep: StepTile = {
    step: ids[stageKeys.length + 1],
    link: walk ? "stitched test blocks · α Calmar" : "test · Calmar",
    headline: !run
      ? NOT_RUN
      : running
        ? "pending"
        : grade
          ? grade.alpha_pnl !== undefined
            ? `α Calmar ${fmtNum(grade.calmar)} · α PnL ${fmtNum(grade.alpha_pnl)} (β ${fmtNum(grade.beta_pnl)})`
            : `Calmar ${fmtNum(grade.calmar)} · DD ${fmtPct(grade.max_dd_pct)}`
          : "n/a",
    detail: [
      ...(trainWindow ? [`training ${trainWindow}`] : []),
      ...(walk ? [walkLine(walk)] : []),
      !run ? "rule: max drawdown ≤ 25%"
        : grade
          ? `return ${fmtPct(grade.total_return)} · ${grade.n_decisions} trades`
            + (grade.ann_return !== undefined
              ? ` · ann. ${fmtPct(grade.ann_return)} (page) / ${fmtPct(grade.ann_return_capital ?? 0)} (capital)`
              : "")
            + (grade.alpha_ann_return_capital !== undefined
              ? ` · α ann. ${fmtPct(grade.alpha_ann_return_capital)} (capital)`
              : "")
          : "n/a",
      ...(!run ? [] : [grade ? `official risk ${fmtNum(grade.risk_score, 2)} · rule: DD ≤ 25%` : "n/a"]),
    ],
    info: stepInfo(ids[stageKeys.length + 1],
      walk ? TRAINING_STEP_INFO.gradeWalk : TRAINING_STEP_INFO.grade),
  };

  const gateStep: StepTile = {
    step: ids[stageKeys.length + 2],
    link: walk ? "walk-forward · α vs β" : "untouched test span",
    headline: !run
      ? NOT_RUN
      : running
        ? "pending"
        : gate
          ? gate.winner?.alpha_pnl !== undefined
            ? `α ${fmtNum(gate.winner.alpha_pnl)} vs ${fmtNum(gate.baseline?.alpha_pnl)} (β ${fmtNum(gate.winner.beta_pnl)})`
            : `trained ${fmtNum(gate.winner?.calmar)} vs baseline ${fmtNum(gate.baseline?.calmar)}`
          : "not run",
    detail: [
      ...(walk ? [walkLine(walk)] : []),
      ...(walk && walk.alpha ? [alphaLine(walk)] : []),
      !run
        ? "trained vs gate-only baseline"
        : gate
          ? `max DD ${fmtPct(gate.winner?.max_dd_pct)} vs ${fmtPct(gate.baseline?.max_dd_pct)}`
          : "n/a",
      ...(!run ? [] : [gate
        ? `official risk ${fmtNum(gate.winner?.risk_score, 2)} vs ${fmtNum(gate.baseline?.risk_score, 2)}`
        : "the test span was switched off (--test-frac 0)"]),
      ...(gate?.winner?.ann_return !== undefined
        ? [`ann. ${fmtPct(gate.winner.ann_return)} vs ${fmtPct(gate.baseline?.ann_return ?? 0)} (page)`
          + ` · ${fmtPct(gate.winner.ann_return_capital ?? 0)} vs ${fmtPct(gate.baseline?.ann_return_capital ?? 0)} (capital)`]
        : []),
      ...gateUncertaintyLines(gate),
      ...gateDiagnosticsLines(run),
    ],
    info: stepInfo(ids[stageKeys.length + 2],
      walk ? TRAINING_STEP_INFO.shipGateWalk : TRAINING_STEP_INFO.shipGate),
  };

  return [baselines, ...stageTiles, gradeStep, gateStep];
}

/** A walk-forward run's own tile line: the blocks it walked and the
 *  decay it graded with (report.walkforward). */
function walkLine(walk: WalkForwardBlock): string {
  const plan = walk.plan ?? {};
  const halfLife = walk.cfg?.half_life_rows ?? null;
  return `${plan.n_folds ?? "–"} blocks of ${plan.block_rows ?? "–"} rows · half-life ${halfLife ?? "none"} rows`
    + (walk.weight_shares ? ` · training weight ${fmtPct(walk.weight_shares.training)}` : "");
}

/** The per-block ALPHA/BETA tally line (report.walkforward.alpha — the
 *  alpha/beta grading; absent before): the alpha hit rate over the
 *  blocks, split by the block's own direction (a falling block's alpha
 *  is the avoidance credit — "alpha at zero is already the biggest
 *  win"). */
function alphaLine(walk: WalkForwardBlock): string {
  const a = walk.alpha;
  if (!a || a.n_blocks === 0) return "";
  const hit = a.hit_rate != null ? `${Math.round(a.hit_rate * 100)}%` : "–";
  const up = a.mean_alpha_up != null ? fmtNum(a.mean_alpha_up) : "–";
  const down = a.mean_alpha_down != null ? fmtNum(a.mean_alpha_down) : "–";
  return `α hit ${hit} of ${a.n_blocks} blocks · mean ${fmtNum(a.mean_alpha ?? 0)}`
    + ` (down-blocks ${down} / up-blocks ${up})`
    + ` · α total ${fmtNum(a.alpha_total ?? 0)} vs β ${fmtNum(a.beta_total ?? 0)}`;
}

/** The ship gate's CI-support lines (the block-bootstrap uncertainty
 *  bundle): the binding stationary CI + the P(better) — under the
 *  alpha/beta grading the ALPHA annualized CI (the strategy vs
 *  buy-and-hold), beside the Δ-vs-naive row; empty on runs recorded
 *  before the layer (or a skipped computation — that case rides one
 *  explanatory line). */
function gateUncertaintyLines(gate: GateBlock | null): string[] {
  const u = gate?.uncertainty;
  if (!u) return [];
  if (u.skipped_reason) {
    return [`bootstrap skipped (${u.skipped_reason}) — point rule stood alone`];
  }
  const aRow = u.stationary?.alpha_annualized;
  const dRow = u.stationary?.delta_annualized;
  if (!dRow || dRow.ci_low === null || dRow.ci_high === null) {
    if (!aRow || aRow.ci_low === null || aRow.ci_high === null) return [];
  }
  const lines: string[] = [];
  if (aRow && aRow.ci_low !== null && aRow.ci_high !== null) {
    const support = aRow.ci_low > 0 ? "CI support" : "CI UNSUPPORTED";
    lines.push(
      `α ann ${Math.round(u.level * 100)}% CI [${fmtPct(aRow.ci_low)}, ${fmtPct(aRow.ci_high)}] vs buy-and-hold · ${support}`,
      `P(α > 0) ${fmtPct(aRow.p_better ?? 0)}`,
    );
  }
  if (dRow && dRow.ci_low !== null && dRow.ci_high !== null) {
    lines.push(
      `Δret ${Math.round(u.level * 100)}% CI [${fmtPct(dRow.ci_low)}, ${fmtPct(dRow.ci_high)}] vs naive`
        + ` · P(trained better) ${fmtPct(dRow.p_better ?? 0)}`,
    );
  }
  return lines;
}

/** The report-only diagnostics lines (CSCV PBO + Deflated Sharpe). */
function gateDiagnosticsLines(run: TrainRunRow | null): string[] {
  const d = run?.report?.diagnostics;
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
      { step: LEGACY_STEP_IDS[0], link: "training · Calmar", headline: NOT_RUN,
        detail: ["gate-only naive vs full-naive kernel"], info: stepInfo(LEGACY_STEP_IDS[0], TRAINING_STEP_INFO.baselines) },
      { step: LEGACY_STEP_IDS[1], link: "coordinate sweeps", headline: NOT_RUN,
        detail: ["one weight moves, the rest held fixed"], info: stepInfo(LEGACY_STEP_IDS[1], TRAINING_STEP_INFO.sweep) },
      { step: LEGACY_STEP_IDS[2], link: "test · Calmar", headline: NOT_RUN,
        detail: ["rule: max drawdown ≤ 25%"], info: stepInfo(LEGACY_STEP_IDS[2], TRAINING_STEP_INFO.grade) },
      { step: LEGACY_STEP_IDS[3], link: "untouched test span", headline: NOT_RUN,
        detail: ["trained vs gate-only baseline"], info: stepInfo(LEGACY_STEP_IDS[3], TRAINING_STEP_INFO.shipGate) },
    ];
  }

  const grade = run.test_metrics;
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
      link: "training · Calmar",
      headline: running
        ? "running…"
        : trials.length >= 2
          ? `seed = the better baseline (loss ${fmtNum(Math.min(trials[0].search_loss, trials[1].search_loss))})`
          : `${nEvaluated} evaluated`,
      detail: [
        "gate-only naive (the production default) vs full-naive kernel",
        "the better one seeds the sweep",
      ],
      info: stepInfo(LEGACY_STEP_IDS[0], TRAINING_STEP_INFO.baselines),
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
      info: stepInfo(LEGACY_STEP_IDS[1], TRAINING_STEP_INFO.sweep),
    },
    {
      step: LEGACY_STEP_IDS[2],
      link: "test · Calmar",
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
      info: stepInfo(LEGACY_STEP_IDS[2], TRAINING_STEP_INFO.grade),
    },
    {
      step: LEGACY_STEP_IDS[3],
      link: "untouched test span",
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
          : "the test span was switched off (--test-frac 0)",
      ],
      info: stepInfo(LEGACY_STEP_IDS[3], TRAINING_STEP_INFO.shipGate),
    },
  ];
}

/** An oracle bundle's annualized return ("n/a" on a bundle recorded
 *  without the account's reading). */
function oracleAnn(b: CalmarBundle | null | undefined): string {
  return b && b.annualized !== undefined ? fmtPct(b.annualized) : "n/a";
}

function oracleAccount(b: CalmarBundle | null | undefined): string {
  return b && b.account_pnl !== undefined ? fmtNum(b.account_pnl, 1) : "n/a";
}

/** The ORACLE trainer's tiles — the four tags of the flat sweep (the
 *  oracle's method has no stages), each carrying the ACCOUNT's reading:
 *  the production default (the compounding swing account) → every model
 *  of the closed space replayed once → the winner's test grade
 *  → the gate against the default. */
function buildOracleTiles(
  run: TrainRunRow | null,
  trials: readonly TrainTrialRow[],
): StepTile[] {
  const running = run?.status === "running";
  // Trial 0 is the production default; the winner is the run's own.
  const defaultTrial = trials.find((t) => t.trial_no === 0) ?? null;
  const winnerTrial = trials.find((t) => t.trial_no === run?.winner_trial_no) ?? null;
  const winnerModel = run?.winner_kernel
    ? readOracleModel(run.winner_kernel)
    : winnerTrial ? readOracleModel(winnerTrial.kernel) : null;
  const winnerKnobs = winnerTrial
    ? oracleTrialKnobs(winnerTrial.kernel)
    : winnerModel ? oracleKnobs(winnerModel) : null;
  const defaultWon = run?.winner_trial_no === 0;
  const grade = run?.test_metrics ?? null;
  const gate = run?.report?.gate ?? null;
  const spend = oracleGridSpend(run);

  return [
    {
      step: LEGACY_STEP_IDS[0],
      link: "training · PNL / return",
      headline: !run
        ? NOT_RUN
        : running
          ? "running…"
          : defaultTrial
            ? `annualized ${oracleAnn(defaultTrial.search_metrics)}`
            : "n/a",
      detail: [
        !run
          ? "the production default — the compounding swing account"
          : defaultTrial
            ? `account PNL ${oracleAccount(defaultTrial.search_metrics)}`
              + ` · ${defaultTrial.search_metrics.n_trades} exits`
              + ` · worst DD ${fmtPct(defaultTrial.search_metrics.max_dd_pct)}`
            : "n/a",
        !run
          ? "the point every candidate must beat"
          : defaultTrial
            ? `${oracleTrialKnobs(defaultTrial.kernel)} — the production default`
            : "n/a",
      ],
      info: stepInfo(LEGACY_STEP_IDS[0], ORACLE_STEP_INFO.baselines),
    },
    {
      step: LEGACY_STEP_IDS[1],
      link: "every model once · closed space",
      headline: !run
        ? NOT_RUN
        : running
          ? "running…"
          : winnerTrial
            ? `${run.n_trials} evaluated · winner annualized ${oracleAnn(winnerTrial.search_metrics)}`
            : `${run.n_trials} evaluated`,
      detail: [
        !run
          ? "every model of the closed space: the account's variants, the positive fixed lots, the fixed-lot grade curve"
          : winnerKnobs
            ? defaultWon ? `${winnerKnobs} — the default kept its seat` : winnerKnobs
            : "n/a",
        run && spend
          ? `${spend.replaysComputed ?? "–"} engine replays run · ${spend.replaysReused ?? "–"} reused one`
          : "a model whose mapping reproduces an already-replayed confidence column reuses that replay",
      ],
      info: stepInfo(LEGACY_STEP_IDS[1], ORACLE_STEP_INFO.sweep),
    },
    {
      step: LEGACY_STEP_IDS[2],
      link: "test · PNL / return",
      headline: !run
        ? NOT_RUN
        : running
          ? "pending"
          : grade
            ? `annualized ${oracleAnn(grade)} · DD ${fmtPct(grade.max_dd_pct)}`
            : "n/a",
      detail: [
        !run
          ? "rule: no code's account draws down more than 25% of its peak"
          : grade
            ? `account PNL ${oracleAccount(grade)} · ${grade.n_trades} exits`
            : "n/a",
        ...(!run ? [] : [grade
          ? `official risk ${fmtNum(grade.risk_score, 2)} · rule: worst account DD ≤ 25%`
          : "n/a"]),
      ],
      info: stepInfo(LEGACY_STEP_IDS[2], ORACLE_STEP_INFO.grade),
    },
    {
      step: LEGACY_STEP_IDS[3],
      link: "untouched test span",
      headline: !run
        ? NOT_RUN
        : running
          ? "pending"
          : !gate
            ? "not run"
            : defaultWon
              ? `the default kept its seat · annualized ${oracleAnn(gate.winner)}`
              : `winner ${oracleAnn(gate.winner)} vs default ${oracleAnn(gate.baseline)}`,
      detail: [
        !run
          ? "the grid's winner vs the production default"
          : gate
            ? `worst DD ${fmtPct(gate.winner?.max_dd_pct)} vs ${fmtPct(gate.baseline?.max_dd_pct)}`
            : "n/a",
        ...(!run ? [] : [gate
          ? defaultWon
            ? `no model beat it — account PNL ${oracleAccount(gate.winner)}`
            : `account PNL ${oracleAccount(gate.winner)} vs ${oracleAccount(gate.baseline)}`
          : "the test span was switched off (--test-frac 0)"]),
      ],
      info: stepInfo(LEGACY_STEP_IDS[3], ORACLE_STEP_INFO.shipGate),
    },
  ];
}

/** The latest / selected run's steps + the gate verdict (the ship
 *  decision: did the trained kernels beat the gate-only baseline on the
 *  untouched test span?). Staged runs render their own staged strip (six
 *  steps; seven on runs recorded before 2026-12-14), pre-staged runs the
 *  legacy four-step one, oracle-trainer runs (or `mode="oracle"` before
 *  any run) the oracle's four-step one. Pass the run's own evaluated
 *  kernels as `trials`. Pass `selectedStep` + `onStepSelect` to make the
 *  tiles clickable (the Training Logs' per-step detail) — omitted, the
 *  strip stays static. */
export function TrainingSteps({
  run,
  trials = [],
  selectedStep,
  onStepSelect,
  mode = "kernel",
}: {
  run?: TrainRunRow;
  trials?: readonly TrainTrialRow[];
  selectedStep?: string;
  onStepSelect?: (step: TrainingStepId) => void;
  /** Which trainer's strip to show before any run is recorded — the
   *  kernel trainer's staged steps (default) or the oracle trainer's four
   *  (Oracle mode). A recorded run always renders its own shape. */
  mode?: "kernel" | "oracle";
}) {
  // A run that failed carries no outcome (the logs dialog shows its error);
  // a pre-kernel header has no kernel to report.
  const kernelRun = run && run.winner_kernel ? run : undefined;
  const shown = kernelRun && kernelRun.status !== "failed" ? kernelRun : null;
  const gate = shown?.report?.gate ?? null;
  // The oracle's two eras: the swing-account trainer's run renders the
  // account's reading; the earlier (2026-12-14) curve-grid run keeps the
  // legacy Calmar tiles and only the chip's words change. In Oracle mode
  // before any run, the oracle's method is shown.
  const oracleRun = isOracleRun(shown);
  const earlier = isEarlierOracleRun(shown);
  const oracle = oracleRun || (mode === "oracle" && !shown);
  const winnerKernel = shown?.winner_kernel ? parseKernel(shown.winner_kernel) : null;
  const oracleModel = oracleRun && shown?.winner_kernel ? readOracleModel(shown.winner_kernel) : null;
  const staged = shown ? isStagedRun(shown) : true;
  const tiles = oracleRun
    ? buildOracleTiles(shown, shown ? trials : [])
    : staged
      ? buildStagedTiles(shown, shown ? trials : [])
      : buildLegacyTiles(shown, shown ? trials : []);
  // An oracle run's ship outcome: the default itself winning the grid
  // keeps the seat (nothing to ship), a strict test win ships the model.
  const oracleDefaultWon = shown?.winner_trial_no === 0;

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
              ? oracleRun
                ? "ORACLE MODEL SHIPPED"
                : earlier ? "A CURVE MODEL SHIPPED · THE EARLIER TRAINER" : "TRAINED KERNELS SHIPPED"
              : oracleRun
                ? (oracleDefaultWon ? "DEFAULT WON THE GRID · NOTHING TO SHIP" : "DEFAULT MODEL RETAINED")
                : earlier ? "CONFIG RETAINED · THE EARLIER TRAINER"
                  : shown?.statics?.ship === "on-complete"
                    ? "TRAINED KERNELS SHIPPED · TEST GATE FAIL (ADVISORY)"
                    : "CURRENT CONFIG RETAINED"}
          />
        )}
      </Box>
      <StepStrip
        tiles={tiles}
        selectedStep={selectedStep}
        onStepSelect={onStepSelect}
      />
      {shown && oracleRun && oracleModel && (
        <Typography
          variant="caption"
          component="div"
          color="text.secondary"
          sx={{ mt: 0.5, fontFamily: "monospace" }}
        >
          {`winner #${shown.winner_trial_no ?? "–"} · ${oracleKnobs(oracleModel)}`
            + (isDefaultModel(oracleModel) ? "  (= the production default)" : "")}
        </Typography>
      )}
      {shown && earlier && (
        <Typography
          variant="caption"
          component="div"
          color="text.secondary"
          sx={{ mt: 0.5 }}
        >
          {`run #${shown.run_id} was recorded by the EARLIER oracle trainer (the ${shown.n_trials}-point fixed-lot grade-curve grid graded by Calmar, before the compounding swing account) — kept as history; its tiles carry that run's Calmar record. Train Model records the swing-account trainer's run.`}
        </Typography>
      )}
      {shown && !oracle && winnerKernel && (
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
