/**
 * trainingSteps — the Singleton trainer's STEP STRIP shape: which stages a
 * run executed, the tile tag of each step, and how a clicked tag maps back
 * to its stage. Pure data + readers over the run header — no components,
 * no copy (the tiles' own text lives in TrainRunReport).
 *
 * Three strip shapes, picked per run:
 *   - staged, since 2026-12-14 (six steps): Baselines → Stage A ·
 *     Families → Stage B · History → Stage C · Scaling → Grade → Ship
 *     gate. The run's own `statics.stages` names its stages.
 *   - staged before the scalers merged (recorded 2026-12-12..14, seven
 *     steps): the amplification and the continuous kernels (then called
 *     the today kernels) were two stages — Stage C · Amplify → Stage D ·
 *     Today.
 *   - legacy (runs recorded before the staged search): the flat sweep's
 *     four steps.
 *
 * The Python truth this mirrors: strategy/factors_and_algos/_kernel/train/
 * search.py (STAGE_ORDER / STAGE_LETTER / STAGE_CODES) and the label_dim
 * domain training_stage (the trials' stage codes).
 *
 * The oracle trainer's runs (statics.method "exhaustive") have no stages:
 * they render the legacy four tags (Baselines → Sweep → Grade → Gate)
 * with the oracle's own reading. One reader here serves every trainer's
 * trials table — a trial's standing against its grade's hard rule.
 */
import type { TrainRunRow, TrainTrialRow } from "@/lib/api-client";
import { isStagedRun } from "@/shared/components/kernel-weights/kernels";

/** One staged-search stage: its letter, its tile name and its trial
 *  ledger's stage code (label_dim training_stage). `amplify` and `today`
 *  are the two scaler stages of runs recorded 2026-12-12..14; `scaling`
 *  (since 2026-12-14) replaced them with one stage — the amplification
 *  grid, the continuous dims' sweeps, the amplification again. */
const STAGE_META = {
  gate: { letter: "A", code: 1, name: "Families" },
  history: { letter: "B", code: 2, name: "History" },
  amplify: { letter: "C", code: 3, name: "Amplify" },
  today: { letter: "D", code: 4, name: "Today" },
  scaling: { letter: "C", code: 5, name: "Scaling" },
} as const;

export type StageKey = keyof typeof STAGE_META;

/** The stages of the current search, and of a run recorded before the
 *  scalers merged. */
const CURRENT_STAGES: readonly StageKey[] = ["gate", "history", "scaling"];
const SPLIT_STAGES: readonly StageKey[] = ["gate", "history", "amplify", "today"];

const stepId = (n: number, what: string): string => `${n} · ${what}`;

/** A staged strip's tile tags — Baselines, one per stage, Grade, Ship
 *  gate — numbered in strip order. */
export function stagedStepIds(stages: readonly StageKey[]): string[] {
  return [
    stepId(1, "Baselines"),
    ...stages.map((key, i) =>
      stepId(i + 2, `Stage ${STAGE_META[key].letter} · ${STAGE_META[key].name}`)),
    stepId(stages.length + 2, "Grade"),
    stepId(stages.length + 3, "Ship gate"),
  ];
}

/** The stages a run executed, in order — its own record
 *  (`statics.stages`, stamped since 2026-12-14). A staged run without the
 *  list was recorded before the scalers merged; no run yet → the current
 *  three. */
export function stagedStageKeys(run: TrainRunRow | null): readonly StageKey[] {
  const recorded = run?.statics?.stages;
  if (Array.isArray(recorded)) {
    const known = recorded.filter((k): k is StageKey =>
      typeof k === "string" && k in STAGE_META);
    if (known.length > 0) return known;
  }
  return run ? SPLIT_STAGES : CURRENT_STAGES;
}

/** The current staged strip's tile tags (six steps) — the click keys of
 *  the clickable strip (Training Logs selects its per-step detail panel
 *  by them). */
export const TRAINING_STEP_IDS: readonly string[] = stagedStepIds(CURRENT_STAGES);

/** The staged strip of runs recorded 2026-12-12..14 (seven steps). */
export const TRAINING_STEP_IDS_SPLIT: readonly string[] = stagedStepIds(SPLIT_STAGES);

/** The pre-staged runs' tile tags (the flat sweep's four steps). */
export const LEGACY_STEP_IDS: readonly string[] = [
  "1 · Baselines",
  "2 · Sweep",
  "3 · Grade",
  "4 · Gate",
];

export type TrainingStepId = string;

export const STEP_BASELINES: string = TRAINING_STEP_IDS[0];

/** The strip hands its tile tag back as a plain string (the shared
 *  StepStrip's contract) — true for a tag any strip shape carries. */
export function isTrainingStepId(step: string): step is TrainingStepId {
  return TRAINING_STEP_IDS.includes(step)
    || TRAINING_STEP_IDS_SPLIT.includes(step)
    || LEGACY_STEP_IDS.includes(step);
}

/** The strip a run renders — its tile tags in order. */
export function stepIdsOf(run: TrainRunRow | null): readonly string[] {
  return isStagedRun(run) ? stagedStepIds(stagedStageKeys(run)) : LEGACY_STEP_IDS;
}

const STAGE_BY_STEP_ID: ReadonlyMap<string, StageKey> = new Map([
  ...TRAINING_STEP_IDS.slice(1, 1 + CURRENT_STAGES.length)
    .map((id, i) => [id, CURRENT_STAGES[i]] as const),
  ...TRAINING_STEP_IDS_SPLIT.slice(1, 1 + SPLIT_STAGES.length)
    .map((id, i) => [id, SPLIT_STAGES[i]] as const),
]);

/** The stage whose tile a step tag names — null for Baselines, Grade and
 *  Ship gate. */
export function stageOfStep(step: string): StageKey | null {
  return STAGE_BY_STEP_ID.get(step) ?? null;
}

/** A stage's ledger code (label_dim training_stage) — the trials a
 *  stage's detail panel lists. */
export function stageCodeOf(key: StageKey): number {
  return STAGE_META[key].code;
}

/** "A · Families" — the stage's face without its "Stage" prefix. */
export function stageHeadingOf(key: StageKey): string {
  return `${STAGE_META[key].letter} · ${STAGE_META[key].name}`;
}

export type RuleKind = "ok" | "violated" | "no trades";

/** A trial's standing against the hard rule of its grade — the kernel
 *  trainer's max-DD cap, the oracle trainer's account drawdown guard. */
export function ruleKind(t: TrainTrialRow): RuleKind {
  if (t.no_trades) return "no trades";
  return t.constraint_ok ? "ok" : "violated";
}
