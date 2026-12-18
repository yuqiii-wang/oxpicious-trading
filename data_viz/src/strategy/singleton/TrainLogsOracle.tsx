/**
 * TrainLogsOracle — the ORACLE trainer's per-step detail panels (the
 * Training Logs' selected step on a run the oracle's own trainer recorded,
 * `_oracle.train` — statics.method "exhaustive"): the four steps of the
 * oracle's exhaustive search, each read the way the page reads a run —
 * the annualized return of the model's ACCOUNT, its account PNL and the
 * worst code's account drawdown against the 25% guard.
 *
 *   1 · Baselines — the PRODUCTION DEFAULT (the compounding swing
 *       account), graded first on the training span;
 *   2 · Sweep — every model of the closed space replayed once: the grid's
 *       table (one row per model — its knobs, annualized return, account
 *       PNL, worst drawdown, exits, its standing against the guard);
 *   3 · Grade — the winner's test grade + the per-code accounts;
 *   4 · Gate — the winner vs the production default on the untouched
 *       test span, the only ship decision.
 *
 * Composed from the pieces every step panel uses (TrainStepPanel's
 * StepPanel / RuleChip, the shared KeyValueTable and ExpandedTable); the
 * kernel trainer's panels (TrainLogsDialog) differ only in what they
 * read. The oracle trainer imports nothing from the kernel trainer and
 * the signal families — neither do these panels.
 */
import { useMemo } from "react";
import { Alert, Box, Typography } from "@mui/material";
import ExpandedTable, { type ExpandedTableColumn } from "@/shared/components/ExpandedTable";
import KeyValueTable, { type KeyValueRow } from "@/shared/components/key-value-table";
import type {
  CalmarBundle,
  GateBlock,
  TrainRunRow,
  TrainTrialRow,
} from "@/lib/api-client";
import { fmtNum, fmtPct } from "@/shared/components/kernel-weights/kernels";
import { RuleChip, StepPanel } from "./TrainStepPanel";
import { LEGACY_STEP_IDS, ruleKind } from "./trainingSteps";
import {
  ORACLE_DD_LIMIT,
  ORACLE_DEFAULT_MODEL,
  isDefaultModel,
  oracleGateVerdict,
  oracleGridAxes,
  oracleGridSpend,
  oracleKnobs,
  oracleModelLabel,
  oracleRuleText,
  oracleTrialKnobs,
  readOracleModel,
} from "./oracleModel";

const MONO = { fontFamily: "monospace" } as const;

function finite(v: unknown): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** A bundle's annualized return / account PNL ("n/a" on a bundle recorded
 *  without the account's reading). */
function annOf(b: CalmarBundle | null | undefined): string {
  return b && b.annualized !== undefined ? fmtPct(b.annualized) : "n/a";
}

function accountOf(b: CalmarBundle | null | undefined): string {
  return b && b.account_pnl !== undefined ? fmtNum(b.account_pnl, 1) : "n/a";
}

function bundleMetric(
  b: CalmarBundle | null | undefined,
  pick: (x: CalmarBundle) => string,
): string {
  return b ? pick(b) : "–";
}

/** A drawdown cell — the guard's red over 25% (the hard rule of the
 *  grade). */
function ddCell(dd: number | null): string {
  return dd === null ? "–" : fmtPct(dd);
}

function ddColor(dd: number | null): string | undefined {
  return dd !== null && dd > ORACLE_DD_LIMIT ? "error.main" : undefined;
}

// ---------------------------------------------------------------------------
//  Per-code accounts — one row per code of a grade (the gate's table adds
//  the default's columns beside the winner's)
// ---------------------------------------------------------------------------

interface PerCodeRow {
  code: string;
  annualized: number | null;
  accountPnl: number | null;
  ddPct: number | null;
  baseAnnualized: number | null;
  baseAccountPnl: number | null;
  baseDdPct: number | null;
}

type PctKey = "annualized" | "ddPct" | "baseAnnualized" | "baseDdPct";

function perCodeRows(
  winner: CalmarBundle | null | undefined,
  baseline?: CalmarBundle | null,
): PerCodeRow[] {
  const codes = new Set([
    ...Object.keys(winner?.per_code ?? {}),
    ...Object.keys(baseline?.per_code ?? {}),
  ]);
  return [...codes].sort().map((code) => {
    const w = winner?.per_code?.[code];
    const b = baseline?.per_code?.[code];
    return {
      code,
      annualized: finite(w?.annualized),
      accountPnl: finite(w?.account_pnl),
      ddPct: finite(w?.dd_pct),
      baseAnnualized: finite(b?.annualized),
      baseAccountPnl: finite(b?.account_pnl),
      baseDdPct: finite(b?.dd_pct),
    };
  });
}

function pctCol(
  key: PctKey,
  label: string,
  group: "Winner" | "Default",
  info: string,
): ExpandedTableColumn<PerCodeRow> {
  return {
    key,
    label,
    align: "right",
    width: 96,
    group,
    info,
    render: (r) => (
      <Typography component="span" sx={{ fontFamily: "monospace", color: ddColor(r[key]) }}>
        {ddCell(r[key])}
      </Typography>
    ),
  };
}

function pnlCol(
  key: "accountPnl" | "baseAccountPnl",
  group: "Winner" | "Default",
): ExpandedTableColumn<PerCodeRow> {
  return {
    key,
    label: "Account PNL",
    align: "right",
    width: 110,
    group,
    render: (r) => (
      <Typography component="span" sx={MONO}>
        {r[key] === null ? "–" : fmtNum(r[key], 1)}
      </Typography>
    ),
  };
}

/** The per-code accounts of a grade; `compare` adds the production
 *  default's three columns beside the winner's (the gate's table). */
function perCodeColumns(compare: boolean): ExpandedTableColumn<PerCodeRow>[] {
  const cols: ExpandedTableColumn<PerCodeRow>[] = [
    {
      key: "code",
      label: "Code",
      width: 90,
      render: (r) => (
        <Typography component="span" sx={{ ...MONO, fontWeight: 600 }}>{r.code}</Typography>
      ),
    },
    pctCol("annualized", "Annualized", "Winner",
      "The account's annualized return on this code (end equity on the start cash 100, compounded over the span) — the page's own reading."),
    pnlCol("accountPnl", "Winner"),
    pctCol("ddPct", "Worst DD", "Winner",
      "The account's worst fall from its running peak wealth on this code; the hard rule keeps every code's under 25%."),
  ];
  if (compare) {
    cols.push(
      pctCol("baseAnnualized", "Annualized", "Default",
        "The production default's (the compounding swing account) annualized return on this code."),
      pnlCol("baseAccountPnl", "Default"),
      pctCol("baseDdPct", "Worst DD", "Default",
        "The production default's worst account drawdown on this code."),
    );
  }
  return cols;
}

function PerCodeTable({
  bundle,
  baseline = null,
  compare = false,
  tableKey,
}: {
  bundle: CalmarBundle | null | undefined;
  baseline?: CalmarBundle | null;
  compare?: boolean;
  tableKey: string;
}) {
  const rows = useMemo(() => perCodeRows(bundle, baseline), [bundle, baseline]);
  if (rows.length === 0) return null;
  return (
    <ExpandedTable<PerCodeRow>
      key={tableKey}
      columns={perCodeColumns(compare)}
      rows={rows}
      rowKey={(r) => r.code}
      maxHeight={320}
      cellPx={0.75}
    />
  );
}

/** A model line for a panel's key-value table: its knobs and its words,
 *  with the default marked. */
function modelLine(model: ReturnType<typeof readOracleModel>, isDefaultSeat: boolean): string {
  return `${oracleKnobs(model)} — ${oracleModelLabel(model)}`
    + (isDefaultSeat || isDefaultModel(model) ? " (the production default)" : "");
}

// ---------------------------------------------------------------------------
//  The four step panels
// ---------------------------------------------------------------------------

/** Step 1 · Baselines — the production default model and its training
 *  grade. */
function BaselinesPanel({ run, trials }: { run: TrainRunRow; trials: TrainTrialRow[] }) {
  const trial = trials.find((t) => t.trial_no === 0) ?? null;
  const model = trial ? readOracleModel(trial.kernel) : null;
  const b = trial?.search_metrics ?? null;
  return (
    <StepPanel
      title="Baselines — the production default model"
      caption={
        <>
          The production default is graded first on the training span: the compounding swing account — an account
          starting at the page&apos;s start cash (100) goes all-in of its whole wealth at a run&apos;s lowest-priced
          BUY pivot and all-out at its sell pivot; a swing that loses after the fills and the fee is not taken.
          It is the point every candidate must beat, and the one the gate compares the grid&apos;s winner against.
          A model is scored by the median per-code annualized return of its account (lower loss is better:
          loss = −annualized), the summed account PNL as the tiebreak, under the guard that no code&apos;s account
          draws down more than {fmtPct(ORACLE_DD_LIMIT, 0)} of its peak wealth.
        </>
      }
    >
      {!run.winner_kernel ? (
        <Alert severity="info">No model recorded for this run.</Alert>
      ) : run.status === "running" ? (
        <Alert severity="info">The default&apos;s grade is written when the run finishes.</Alert>
      ) : !trial ? (
        <Alert severity="info">No baseline trial recorded for this run.</Alert>
      ) : (
        <>
          <Box sx={{ width: "fit-content", maxWidth: "100%" }}>
            <KeyValueTable
              rows={[
                { label: "Model", value: modelLine(model, true) },
                { label: "Annualized", value: annOf(b) },
                { label: "Return", value: fmtPct(b?.total_return) },
                { label: "Account PNL", value: accountOf(b) },
                { label: "Worst DD", value: ddCell(b?.max_dd_pct ?? null) },
                { label: "Exits", value: String(b?.n_trades ?? 0) },
                { label: "Guard", value: oracleRuleText(b) },
                { label: "Loss", value: fmtNum(trial.search_loss, 4) },
              ]}
            />
          </Box>
          <PerCodeTable bundle={b} tableKey={`oracle-base-${run.run_id}`} />
        </>
      )}
    </StepPanel>
  );
}

/** Step 2 · Sweep — every model of the closed space, in trial order. */
function SweepPanel({ run, trials }: { run: TrainRunRow; trials: TrainTrialRow[] }) {
  const sorted = useMemo(() => [...trials].sort((a, b) => a.trial_no - b.trial_no), [trials]);
  const winnerNo = run.winner_trial_no ?? null;
  const spend = oracleGridSpend(run);
  const axes = oracleGridAxes(run);
  const columns = useMemo<ExpandedTableColumn<TrainTrialRow>[]>(() => [
    {
      key: "trial",
      label: "Trial",
      width: 120,
      render: (t) => {
        const marks: string[] = [];
        if (t.trial_no === 0) marks.push("default");
        if (t.trial_no === winnerNo && t.trial_no !== 0) marks.push("winner");
        return (
          <Typography component="span" sx={{ ...MONO, fontWeight: 700 }}>
            {t.trial_no}
            {marks.length > 0 && (
              <Typography component="span" color="text.secondary" sx={{ ml: 0.75, fontWeight: 400 }}>
                {`← ${marks.join(" · ")}`}
              </Typography>
            )}
          </Typography>
        );
      },
    },
    {
      key: "model",
      label: "Model",
      width: 280,
      info: "The model's knobs — Python OracleModelConfig.knobs(). wealth entry=… swings=… is the compounding account (which BUY pivot takes the all-in × which swings are taken); units swings=positive is the positive fixed lots; units p=… floor=… null=… exit=… is the fixed-lot grade curve.",
      render: (t) => (
        <Typography component="span" sx={{ ...MONO, whiteSpace: "nowrap" }}>
          {oracleTrialKnobs(t.kernel)}
        </Typography>
      ),
    },
    {
      key: "annualized",
      label: "Annualized",
      align: "right",
      width: 96,
      info: "The median per-code annualized return of the model's account on the training span — the page's own reading; the trainer's objective.",
      render: (t) => <Typography component="span" sx={MONO}>{annOf(t.search_metrics)}</Typography>,
    },
    {
      key: "accountPnl",
      label: "Account PNL",
      align: "right",
      width: 110,
      info: "The summed account PNL across the codes (net of fees) — the tiebreak of the objective.",
      render: (t) => <Typography component="span" sx={MONO}>{accountOf(t.search_metrics)}</Typography>,
    },
    {
      key: "dd",
      label: "Worst DD",
      align: "right",
      width: 96,
      info: "The worst code's account drawdown from its peak wealth; over 25% the model violates the guard.",
      render: (t) => (
        <Typography component="span" sx={{ ...MONO, color: ddColor(t.search_metrics.max_dd_pct) }}>
          {ddCell(t.search_metrics.max_dd_pct)}
        </Typography>
      ),
    },
    {
      key: "exits",
      label: "Exits",
      align: "right",
      width: 70,
      render: (t) => <Typography component="span" sx={MONO}>{t.search_metrics.n_trades}</Typography>,
    },
    {
      key: "loss",
      label: "Loss",
      align: "right",
      width: 90,
      info: "The loss the grid ranks by (lower is better). A model inside the guard → −median annualized return. A violating model → 100 + 20·deficit − min(annualized, 1000%), so one closer to the 25% rule ranks better. A model that never trades → 1000.",
      render: (t) => <Typography component="span" sx={MONO}>{fmtNum(t.search_loss, 4)}</Typography>,
    },
    {
      key: "rule",
      label: "Guard",
      width: 90,
      render: (t) => <RuleChip kind={ruleKind(t)} />,
    },
  ], [winnerNo]);
  return (
    <StepPanel
      title={`Evaluated models (${sorted.length})`}
      caption={
        <>
          Every model of the oracle&apos;s CLOSED confidence space, replayed once on the same training span —
          nothing is learned, the pivots and their grades are static. Trial 0 is the production default; the
          account&apos;s variants (which BUY pivot takes the all-in × which swings are taken), the positive
          fixed lots and the fixed-lot grade curve follow{axes ? ` (${axes})` : ""}. The lowest loss wins; ties
          keep the earlier trial, so the default keeps its seat.
          {spend && ` ${spend.replaysComputed ?? "–"} engine replays ran, ${spend.replaysReused ?? "–"} models reused an identical confidence column's.`}
        </>
      }
    >
      <ExpandedTable<TrainTrialRow>
        key={`oracle-sweep-${run.run_id}`}
        columns={columns}
        rows={sorted}
        rowKey={(t) => String(t.trial_no)}
        selectedRowKey={winnerNo !== null ? String(winnerNo) : null}
        paginated
        defaultRowsPerPage={25}
        rowsPerPageOptions={[25, 50, 100]}
        maxHeight={480}
        cellPx={0.75}
        emptyState={
          <Alert severity="info">
            {run.status === "running"
              ? "The grid's trials are written when the run finishes."
              : "No trials recorded for this run."}
          </Alert>
        }
      />
    </StepPanel>
  );
}

/** Step 3 · Grade — the winner's test grade (+ the official risk
 *  score, the gate's tiebreak). */
function GradePanel({ run }: { run: TrainRunRow }) {
  const grade = run.test_metrics ?? null;
  const full = run.report?.full_series ?? null;
  const model = run.winner_kernel ? readOracleModel(run.winner_kernel) : null;
  const rows: KeyValueRow[] = grade
    ? [
        { label: "Model", value: modelLine(model, run.winner_trial_no === 0) },
        { label: "Annualized", value: annOf(grade) },
        ...(grade.annualized_min !== undefined
          && grade.annualized_mean !== undefined
          && grade.annualized_max !== undefined
          ? [{
              label: "Across codes",
              value: `min ${fmtPct(grade.annualized_min)} · mean ${fmtPct(grade.annualized_mean)} · max ${fmtPct(grade.annualized_max)}`,
            }]
          : []),
        { label: "Return", value: fmtPct(grade.total_return) },
        { label: "Account PNL", value: accountOf(grade) },
        { label: "Worst DD", value: ddCell(grade.max_dd_pct) },
        { label: "Guard", value: oracleRuleText(grade) },
        { label: "Official risk", value: fmtNum(grade.risk_score, 2) },
        { label: "Exits", value: String(grade.n_trades) },
      ]
    : [];
  return (
    <StepPanel
      title="Out-of-sample grade — the grid's winner"
      caption={
        <>
          The grid&apos;s winner is graded ONCE on the test span — the last part of each code&apos;s
          history the grid never read — by the same PNL / return reading; the official risk score is the
          gate&apos;s tiebreak. Hard rule: no code&apos;s account may draw down more than {fmtPct(ORACLE_DD_LIMIT, 0)} of its peak wealth.
        </>
      }
    >
      {!run.winner_kernel ? (
        <Alert severity="info">No winner recorded for this run — nothing to grade.</Alert>
      ) : run.status === "running" ? (
        <Alert severity="info">The winner is graded when the grid finishes.</Alert>
      ) : !grade ? (
        <Alert severity="info">No test grade recorded.</Alert>
      ) : (
        <>
          <Box sx={{ width: "fit-content", maxWidth: "100%" }}>
            <KeyValueTable rows={rows} />
          </Box>
          <PerCodeTable bundle={grade} tableKey={`oracle-grade-${run.run_id}`} />
          {full?.winner && (
            <Typography variant="caption" color="text.secondary" component="div">
              {`Full series (report only): annualized ${annOf(full.winner)} · account PNL ${accountOf(full.winner)}`
                + ` · worst DD ${fmtPct(full.winner.max_dd_pct)} · official risk ${fmtNum(full.winner.risk_score, 2)}`}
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
  winner: string;
  baseline: string;
}

function gateRows(gate: GateBlock, winnerModel: string, baselineModel: string): GateMetricRow[] {
  const w = gate.winner;
  const b = gate.baseline;
  return [
    { metric: "Model", winner: winnerModel, baseline: baselineModel },
    { metric: "Annualized", winner: bundleMetric(w, annOf), baseline: bundleMetric(b, annOf) },
    {
      metric: "Return",
      winner: bundleMetric(w, (x) => fmtPct(x.total_return)),
      baseline: bundleMetric(b, (x) => fmtPct(x.total_return)),
    },
    { metric: "Account PNL", winner: bundleMetric(w, accountOf), baseline: bundleMetric(b, accountOf) },
    {
      metric: "Worst DD",
      winner: bundleMetric(w, (x) => ddCell(x.max_dd_pct)),
      baseline: bundleMetric(b, (x) => ddCell(x.max_dd_pct)),
    },
    {
      metric: "Official risk",
      winner: bundleMetric(w, (x) => fmtNum(x.risk_score, 2)),
      baseline: bundleMetric(b, (x) => fmtNum(x.risk_score, 2)),
    },
    {
      metric: "Exits",
      winner: bundleMetric(w, (x) => String(x.n_trades)),
      baseline: bundleMetric(b, (x) => String(x.n_trades)),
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
    key: "winner",
    label: "Winner (grid)",
    align: "right",
    render: (r) => (
      <Typography
        component="span"
        sx={{ ...MONO, fontWeight: 700, color: "primary.main", whiteSpace: "nowrap" }}
      >
        {r.winner}
      </Typography>
    ),
  },
  {
    key: "baseline",
    label: "Production default",
    align: "right",
    render: (r) => (
      <Typography component="span" sx={{ ...MONO, whiteSpace: "nowrap" }}>
        {r.baseline}
      </Typography>
    ),
  },
];

/** Step 4 · Gate — the winner vs the production default on the untouched
 *  test span, the only ship decision (the point rule alone — no bootstrap:
 *  the inputs are hindsight labels). */
function GatePanel({ run }: { run: TrainRunRow }) {
  const gate = run.report?.gate ?? null;
  const fullSeries = run.report?.full_series ?? null;
  const winnerModel = run.winner_kernel ? readOracleModel(run.winner_kernel) : null;
  return (
    <StepPanel
      title="Gate — the winner vs the production default (untouched test span)"
      caption={
        <>
          The grid&apos;s winner and the production default are graded once more on the untouched test
          span — the last part of the history, which no step before this one has read. The winner ships only on
          a strict win (loss, then account PNL, then official risk): its model is upserted as the trained
          config and the final oracle run replays with it. A tie, a loss, or the default itself winning the grid
          writes nothing — the oracle keeps the default. The point rule alone decides a ship (no bootstrap: the
          inputs are hindsight labels).
        </>
      }
    >
      {!run.winner_kernel ? (
        <Alert severity="info">No winner recorded for this run — no gate to run.</Alert>
      ) : run.status === "running" ? (
        <Alert severity="info">The gate grades the winner and the default when the grid finishes.</Alert>
      ) : (
        <>
          <Alert severity={gate?.passed === true ? "success" : "info"}>
            {oracleGateVerdict(run, gate)}
          </Alert>
          {gate && (
            <>
              <Box sx={{ width: "fit-content", maxWidth: "100%" }}>
                <ExpandedTable<GateMetricRow>
                  key={`oracle-gate-${run.run_id}`}
                  columns={gateColumns}
                  rows={gateRows(gate, oracleKnobs(winnerModel), oracleKnobs(ORACLE_DEFAULT_MODEL))}
                  rowKey={(r) => r.metric}
                  cellPx={0.75}
                />
              </Box>
              <PerCodeTable
                bundle={gate.winner}
                baseline={gate.baseline}
                compare
                tableKey={`oracle-gate-codes-${run.run_id}`}
              />
            </>
          )}
          {!gate && (
            <Alert severity="info">
              The gate did not run — the test span was switched off (--test-frac 0, study mode); the winner then
              ships ungated.
            </Alert>
          )}
          {fullSeries && (
            <Typography variant="caption" color="text.secondary" component="div">
              {`Full-series report: winner annualized ${annOf(fullSeries.winner)} · account PNL ${accountOf(fullSeries.winner)}`
                + ` · default annualized ${annOf(fullSeries.baseline)} · account PNL ${accountOf(fullSeries.baseline)}`}
            </Typography>
          )}
        </>
      )}
    </StepPanel>
  );
}

/** The selected step's detail panel — the oracle strip's click lands here
 *  (its four tags are the flat sweep's). */
export function OracleStepDetail({
  step,
  run,
  trials,
}: {
  step: string;
  run: TrainRunRow;
  trials: TrainTrialRow[];
}) {
  if (step === LEGACY_STEP_IDS[1]) return <SweepPanel run={run} trials={trials} />;
  if (step === LEGACY_STEP_IDS[2]) return <GradePanel run={run} />;
  if (step === LEGACY_STEP_IDS[3]) return <GatePanel run={run} />;
  return <BaselinesPanel run={run} trials={trials} />;
}
