/**
 * TrainConfigsDialog — "Model Configs (DB)" view of the Train Model split
 * button's dropdown: the trained WEIGHTS, nothing else (2026-12-15,
 * user-directed "refactor the UI of model config to only keep weights,
 * shares and factors, remove redundant texts and notes and descriptions
 * to keep it concise").
 *
 * Reads strategy.algo_configs + the training runs via GET
 * /api/strategy/singleton/train-info and shows, for a portfolio strategy:
 *
 *   - CONVOLUTION KERNELS (active) — the kernel set the NEXT Run Strategy
 *     blends with: the latest trained row's kernels, else the neutral
 *     kernel (the naive gate — every family 1.0 — history off, continuous
 *     dims 0). THREE WEIGHT TABLES, ALL BY KERNEL AND DIMENSION
 *     (2026-12-15, user-directed "refactor gate and history to reference
 *     3 · CONTINUOUS KERNELS to by kernel and dimension"):
 *     1 · GATE (one row per gate dim under its kernel group — custom
 *     (its individual rules; the netted family dim was removed the same
 *     day, user-directed "remove custom (netted)"), short term movs (the
 *     families), compounding (the co-fire signals) — weight + share;
 *     the AMPLIFICATION its own group's row), 2 · HISTORY (one row per
 *     lag day t-1..t-10 under its kernel — the descriptor: Count, Total
 *     confidence, Single Max confidence; a row trained before `any` /
 *     `mean` left the search adds their groups) and 3 · CONTINUOUS
 *     KERNELS (every dim of the security type under its family: weight —
 *     a plain number like every other kernel; the value it scales is the
 *     dim's mapped rolling score).
 *   - The config ROWS, each expanding to the same tables: DEFAULT (the
 *     code default — a portfolio key never gains a stored default row)
 *     and the TRAINED rows (one per train date; the LATEST is the active
 *     config the loader picks — ORDER BY start_date DESC).
 *
 * A weight is its number — 0 included (a family out of the gate, a cell
 * out of the history, a dim switched off). What each kernel reads and
 * how the trainer searched it is the Training Logs' (the run's steps and
 * trial ledger); the fixed execution params and the raw payload stay in
 * the DB row.
 *
 * A single-family strategy has no kernels to show (the trainer needs at
 * least two families) — the dialog says so and lists the rows' params.
 *
 * The ORACLE mode (`strategyName` "oracle") has NO kernel blocks — the
 * oracle is solo: never blended with a signal family, never trained by
 * the kernel trainer. It shows its OWN strip (the oracle trainer's four
 * steps — TrainRunReport's oracle shape) and the ORACLE MODEL section
 * (OracleModelSection, 2026-12-15): the active model's three decisions
 * (the compounding swing account), the trainer's objective and guard,
 * the closed space it replays, the replay's pins.
 */
import { useEffect, useState, type ReactNode } from "react";
import {
  Alert,
  Box,
  Chip,
  CircularProgress,
  Dialog,
  DialogContent,
  DialogTitle,
  IconButton,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tooltip,
  Typography,
} from "@mui/material";
import RefreshIcon from "@mui/icons-material/Refresh";
import CodeView from "@/shared/components/CodeView";
import { InfoMark } from "@/shared/components/description/InfoMark";
import KeyValueTable, { type KeyValueRow } from "@/shared/components/key-value-table";
import { fetchTrainInfo, type TrainConfigRow, type TrainInfoResponse, type TrainRunRow } from "@/lib/api-client";
import { fmtDate, fmtDateTimeShanghai } from "@/shared/datetime";
import type { StrategySecType } from "@shared/types";
import { TrainingSteps } from "./TrainRunReport";
// THE MODEL CONFIGS TEMPLATE — the three weight tables live in the shared
// kernel-weights kit (the Forecast page's model config renders the same).
import { KernelWeights } from "@/shared/components/kernel-weights/KernelWeights";
import { fmtNum, fmtPct } from "@/shared/components/kernel-weights/kernels";
import {
  ORACLE_ALGO,
  ORACLE_DEFAULT_CONFIG_ROW,
  ORACLE_MODEL_INFO,
  ORACLE_REPLAY_ROWS,
  activeOracleModel,
  isDefaultModel,
  isEarlierOracleRun,
  isOracleRun,
  isSwingModelRow,
  oracleKnobs,
  oracleModelLabel,
  oracleModelRows,
} from "./oracleModel";
import {
  NEUTRAL_DEFAULT_PARAMS,
  activeKernel,
  familiesOfStrategyName,
  isParamsRecord,
  parseKernel,
  type KernelView,
} from "@/shared/components/kernel-weights/kernels";

export interface TrainConfigsDialogProps {
  open: boolean;
  onClose: () => void;
  code: string;
  secType: StrategySecType;
  strategyName: string;
}

function fmtVal(v: unknown): string {
  if (typeof v === "number") {
    return Number.isInteger(v) ? String(v) : v.toFixed(6);
  }
  if (v !== null && typeof v === "object") {
    // nested param payloads (e.g. the kernel config block) — render as
    // JSON instead of "[object Object]"
    return JSON.stringify(v);
  }
  return String(v);
}

/** A config row's params as stored — the single-family fallback (a
 *  strategy without kernels has only its fixed params to list). */
function ParamsTable({ params }: { params: Record<string, unknown> }) {
  const keys = Object.keys(params).sort();
  if (keys.length === 0) {
    return <Typography variant="body2" color="text.secondary">(empty)</Typography>;
  }
  return (
    <Table size="small" sx={{ "& th, & td": { px: 1, py: 0.5 } }}>
      <TableHead>
        <TableRow>
          <TableCell width="45%">Param</TableCell>
          <TableCell>Value</TableCell>
        </TableRow>
      </TableHead>
      <TableBody>
        {keys.map((k) => (
          <TableRow key={k} hover>
            <TableCell sx={{ fontFamily: "monospace" }}>{k}</TableCell>
            <TableCell sx={{ fontFamily: "monospace" }}>{fmtVal(params[k])}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

function ConfigCard({
  label,
  chip,
  chipColor,
  config,
  note,
  defaultExpanded,
  children,
}: {
  label: string;
  chip?: string;
  chipColor?: "default" | "primary" | "success" | "warning";
  config: TrainConfigRow;
  /** One caption line under the header (the oracle rows'). */
  note?: string;
  defaultExpanded?: boolean;
  /** The expanded body over the row's own params — the kernel weights
   *  for a portfolio row; the stored params table when it yields none. */
  children?: (params: Record<string, unknown>) => ReactNode;
}) {
  const [expanded, setExpanded] = useState(Boolean(defaultExpanded));
  return (
    <Box
      sx={{
        border: 1,
        borderColor: "divider",
        borderRadius: 1.5,
        overflow: "hidden",
        mb: 1.5,
      }}
    >
      <Box
        sx={{
          display: "flex",
          alignItems: "center",
          gap: 1,
          px: 1.5,
          py: 1,
          cursor: "pointer",
          bgcolor: "action.hover",
          userSelect: "none",
        }}
        onClick={() => setExpanded((e) => !e)}
      >
        <Typography variant="subtitle2" sx={{ flex: 1 }}>
          {label}
        </Typography>
        {chip && <Chip size="small" color={chipColor} label={chip} />}
        <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>
          {config.start_date ? fmtDate(config.start_date) : "?"} → {config.end_date ? fmtDate(config.end_date) : "?"}
          {config.updated_at
            ? ` · upd ${fmtDateTimeShanghai(config.updated_at).slice(0, 17)}`
            : ""}
        </Typography>
        <Typography variant="body2">{expanded ? "▾" : "▸"}</Typography>
      </Box>
      {expanded && (
        <Box sx={{ px: 1.5, py: 1, maxHeight: 560, overflow: "auto" }}>
          {note && (
            <Typography variant="caption" color="text.secondary" component="div" sx={{ mb: 0.5 }}>
              {note}
            </Typography>
          )}
          {children?.(config.params) ?? <ParamsTable params={config.params} />}
        </Box>
      )}
    </Box>
  );
}

/** The DEFAULT config shown while nothing is stored for the key ("not yet
 *  run nor trained"): the untrained default payload (the neutral kernel —
 *  every gate weight 1.0, history off, continuous dims 0 — kernels
 *  .NEUTRAL_DEFAULT_PARAMS, the display mirror of Python's
 *  DEFAULT_KERNEL.params_dump()) on the reserved wide default range, so
 *  the card reads like the row the first Run Strategy would persist. A
 *  portfolio key never gains a stored default row (ensure_default_config
 *  writes under family names), so for it this card is the standing
 *  default, not a placeholder. */
const NEUTRAL_DEFAULT_CONFIG_ROW: TrainConfigRow = {
  start_date: "1900-01-01",
  end_date: "9999-12-31",
  params: { ...NEUTRAL_DEFAULT_PARAMS },
  updated_at: null,
};

/** A config card's caption for an oracle SWING model row: its engine
 *  confidence is a quantity (the account / a full lot), not a score. */
const SWING_MODEL_NOTE =
  "an oracle swing model — a BUY's engine confidence is its ALL-IN quantity (the whole account at the fill; fixed lots take a full lot), not a 0-100 score; the decision table shows the model's own confidence beside it.";

const NEUTRAL_KERNEL: KernelView = { gate: {}, history: [], amplify: 1, dims: [], positionWindow: 252 };

/** The latest kernel-trainer run's train-gate verdict, exactly as the run
 *  recorded it. Since 2026-12-16 the verdict is ADVISORY (user-directed
 *  "ship on every training": every completed study upserts its kernels;
 *  `statics.ship === "on-complete"` stamps the runs recorded since) — a
 *  FAIL there means the kernels shipped anyway. A run recorded before the
 *  change (no stamp) with a FAIL really did retain the previous config —
 *  the chip says so. */
function GateVerdictLine({ run }: { run?: TrainRunRow | null }) {
  const gate = run?.report?.gate;
  if (!gate) return null;
  const shippedAnyway = run?.statics?.ship === "on-complete";
  const dAnn = gate.uncertainty?.stationary?.delta_annualized;
  return (
    <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap", mt: 0.5 }}>
      <Chip
        size="small"
        color={gate.passed ? "success" : "warning"}
        variant={gate.passed ? "filled" : "outlined"}
        label={gate.passed
          ? "Test gate PASS · shipped"
          : shippedAnyway ? "Test gate FAIL · shipped (advisory)" : "Test gate FAIL · config retained"}
      />
      <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>
        run #{run?.run_id}
        {gate.winner && gate.baseline
          ? ` · winner loss ${fmtNum(gate.winner.loss)} vs baseline ${fmtNum(gate.baseline.loss)}`
          : ""}
        {dAnn?.ci_low != null && dAnn?.ci_high != null
          ? ` · Δann CI [${fmtPct(dAnn.ci_low)}, ${fmtPct(dAnn.ci_high)}]`
          : ""}
      </Typography>
    </Box>
  );
}

/** The active kernel set — the latest trained row's, else the neutral one
 *  — and where it comes from, with the latest training's test gate verdict
 *  (advisory since 2026-12-16 — the kernels ship on every completed
 *  study). */
function ActiveKernelSection({
  data,
  strategyName,
  secType,
}: {
  data: TrainInfoResponse;
  strategyName: string;
  secType: string;
}) {
  const families = familiesOfStrategyName(strategyName);
  const active = activeKernel(data.trained[0] ?? null, strategyName, secType);
  const kernel = active.kernel ?? NEUTRAL_KERNEL;
  const latestRun = data.runs[0];
  // The active row's no_action block — the admission flags the Train
  // Model admission stage searched (absent on rows recorded before the
  // feature → no table).
  const activeParams = isParamsRecord(data.trained[0]?.params)
    ? data.trained[0].params : null;
  const activeParamsNoAction = isParamsRecord(activeParams?.no_action)
    ? activeParams.no_action : null;
  return (
    <Box sx={{ border: 1, borderColor: "divider", borderRadius: 1.5, px: 1.25, py: 1, mb: 1.5 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
        <Typography variant="subtitle2">Convolution kernels (active)</Typography>
        <Chip
          size="small"
          color={active.source === "trained" ? "primary" : "default"}
          variant={active.source === "trained" ? "filled" : "outlined"}
          label={active.source === "trained" ? "trained" : "default"}
        />
        <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>
          {active.note}
        </Typography>
      </Box>
      <GateVerdictLine run={latestRun} />
      <KernelWeights
        families={families}
        kernel={kernel}
        secType={secType}
        noAction={activeParamsNoAction}
      />
    </Box>
  );
}

/** Collapsed exactness fallback: the active params verbatim. */
function RawJsonBlock({ params }: { params: Record<string, unknown> }) {
  const [open, setOpen] = useState(false);
  return (
    <Box sx={{ mb: 1.5 }}>
      <Box
        sx={{ display: "flex", alignItems: "center", gap: 1, cursor: "pointer", userSelect: "none" }}
        onClick={() => setOpen((o) => !o)}
      >
        <Typography variant="body2">
          {open ? "▾" : "▸"} Raw params JSON (active)
        </Typography>
      </Box>
      {open && (
        <Box sx={{ mt: 0.5 }}>
          <CodeView code={JSON.stringify(params, null, 2)} language="text" copyable maxHeight={320} />
        </Box>
      )}
    </Box>
  );
}

/** The ORACLE mode's active model — what the next Run Strategy / Train
 *  Model replays the pivots with: the model's three decisions, the
 *  trainer's objective and guard, the closed space it replays and the
 *  replay's pins. The kernel trainer's three blocks have no part here —
 *  the oracle is solo (never blended with a signal family, never trained
 *  by the kernel trainer). */
function OracleModelSection({ data }: { data: TrainInfoResponse }) {
  const active = activeOracleModel(data);
  const model = active.model;
  const isTrained = active.source === "trained";
  // The active params verbatim: the trained row's, else the stored
  // default row's, else the UNTRAINED default (the oracle model payload
  // mirrored from Python — what the key runs before anything is stored).
  const stored = isTrained ? data.trained[0]?.params : data.default?.params;
  const activeParams = isParamsRecord(stored) ? stored : ORACLE_DEFAULT_CONFIG_ROW.params;
  const choiceRows: KeyValueRow[] = [
    {
      label: "sizing",
      value: "wealth — the compounding account (the default) | units — fixed lots: a BUY buys its stored grade as units, a SELL exits the grade fraction of the book",
    },
    {
      label: "entry",
      value: "first — all-in at the run's first BUY pivot | lowest — the account waits in cash for the run's lowest-priced BUY pivot (the default)",
    },
    {
      label: "swings",
      value: "all — every swing is taken | positive — a swing that loses after the fills and the fee is not taken (the default); the open frontier swing is always taken",
    },
    {
      label: "grade curve",
      value: "under fixed lots only: conf = 100·(grade/100)^p with a floor, a frontier replay size and the exit mode (192 points incl. the identity) — the replay until 2026-12-15",
    },
    {
      label: "Objective",
      value: "the HIGHEST PNL / return the page shows — the median per-code annualized return of the model's account (end equity on the start cash 100, compounded over the span); the summed account PNL is the tiebreak",
    },
    {
      label: "Guard",
      value: "hard rule — no code's account draws down more than 25% of its peak wealth",
    },
    {
      label: "Ship",
      value: "the grid's winner ships only on a strict test win over the production default (the point rule alone — the inputs are hindsight labels, no bootstrap); the default itself winning writes nothing",
    },
  ];
  const pinRows: KeyValueRow[] = ORACLE_REPLAY_ROWS.map((r) => ({ label: r.label, value: r.meaning }));
  return (
    <Box sx={{ border: 1, borderColor: "divider", borderRadius: 1.5, px: 1.25, py: 1, mb: 1.5 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
        <Typography variant="subtitle2">
          Oracle model (active)
          <InfoMark title={ORACLE_MODEL_INFO.title} description={ORACLE_MODEL_INFO.description} />
        </Typography>
        <Chip
          size="small"
          color={isTrained ? "primary" : "default"}
          variant={isTrained ? "filled" : "outlined"}
          label={isDefaultModel(model) ? (isTrained ? "the default model" : "default") : "trained"}
        />
        <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>
          {oracleKnobs(model)}
        </Typography>
        <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>
          {active.note}
        </Typography>
      </Box>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1, mb: 0.25 }}>
        {`THE MODEL — ${oracleModelLabel(model)}`}
      </Typography>
      <KeyValueTable rows={oracleModelRows(model).map((r) => ({ label: r.label, value: r.meaning }))} />
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1, mb: 0.25 }}>
        CHOICES — the closed space the oracle trainer replays
      </Typography>
      <KeyValueTable rows={choiceRows} />
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1, mb: 0.25 }}>
        REPLAY PINS — never searched
      </Typography>
      <KeyValueTable rows={pinRows} />
      <Box sx={{ mt: 1 }}>
        <RawJsonBlock params={activeParams} />
      </Box>
    </Box>
  );
}

export function TrainConfigsDialog(props: TrainConfigsDialogProps) {
  const { open, onClose, code, secType, strategyName } = props;
  const [data, setData] = useState<TrainInfoResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Fetch on open (+ manual refresh). Plain-fetch client — always fresh.
  // `strategyName` is the FT-LESS config key the trainer writes under
  // (family name / "portfolio:…") — passed through verbatim so the
  // dialog shows the rows for the ACTUAL selection.
  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    setLoading(true);
    setError(null);
    fetchTrainInfo(code, secType, strategyName)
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
  }, [open, code, secType, strategyName]);

  const families = familiesOfStrategyName(strategyName);
  // The ORACLE mode's key — the oracle is solo (no signal family): its
  // strip + model section replace the kernel blocks.
  const oracle = families.length === 0
    && strategyName.replace(/_ft\d+$/, "") === ORACLE_ALGO;
  // The oracle strip reports the latest run when it is the oracle
  // trainer's (the swing-account run by its era stamp, the earlier
  // trainer's curve-grid run as its Calmar record); the evaluated models
  // come with the same payload.
  const latest = data?.runs[0];
  const stepsRun = oracle && latest && (isOracleRun(latest) || isEarlierOracleRun(latest))
    ? latest
    : undefined;
  const stepsTrials = stepsRun && data?.trials_run_id === stepsRun.run_id
    ? data.trials
    : [];
  const portfolio = families.length >= 2;
  // A config row's kernel — its `kernel` block in cell form (the gate's
  // unnamed families read 0, an empty map the naive gate — gateDimsOf).
  const weightsOf = (params: Record<string, unknown>): ReactNode => {
    const parsed = isParamsRecord(params.kernel) ? parseKernel(params.kernel, secType) : null;
    const noAction = isParamsRecord(params.no_action) ? params.no_action : null;
    return parsed
      ? <KernelWeights families={families} kernel={parsed} secType={secType} noAction={noAction} />
      : null;
  };

  return (
    // xl: the three weight tables sit on one row of the dialog (the
    // history tensor is the widest); they wrap below that width.
    <Dialog open={open} onClose={onClose} maxWidth="xl" fullWidth>
      <DialogTitle sx={{ display: "flex", alignItems: "center", gap: 1, pb: 1 }}>
        Model Configs · {secType} {code} · {strategyName}
        <Tooltip title="Refresh from DB">
          <IconButton
            size="small"
            onClick={() => {
              setLoading(true);
              setError(null);
              fetchTrainInfo(code, secType, strategyName)
                .then(setData)
                .catch((e) => setError(String(e instanceof Error ? e.message : e)))
                .finally(() => setLoading(false));
            }}
          >
            <RefreshIcon fontSize="small" />
          </IconButton>
        </Tooltip>
      </DialogTitle>
      <DialogContent dividers>
        {loading && (
          <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
            <CircularProgress size={28} />
          </Box>
        )}
        {error && <Alert severity="error">{error}</Alert>}
        {!loading && !error && data && (
          <>
            {oracle ? (
              <>
                <Box sx={{ mb: 1.5 }}>
                  <TrainingSteps mode="oracle" run={stepsRun} trials={stepsTrials} />
                </Box>
                <OracleModelSection data={data} />
              </>
            ) : portfolio ? (
              <ActiveKernelSection data={data} strategyName={strategyName} secType={secType} />
            ) : (
              <Alert severity="info" sx={{ mb: 1.5 }}>
                The convolution kernels apply to a portfolio of two or more signal families —
                Train Model needs at least two. This strategy has none to show; its config
                rows are listed below.
              </Alert>
            )}
            {data.default ? (
              <ConfigCard
                label="Default (algo DEFAULT_PARAMS)"
                chip="DEFAULT"
                chipColor="default"
                config={data.default}
                note={oracle && isSwingModelRow(data.default) ? SWING_MODEL_NOTE : undefined}
                defaultExpanded={!data.trained.length}
              >
                {portfolio ? weightsOf : undefined}
              </ConfigCard>
            ) : oracle ? (
              <ConfigCard
                label="Default (code default — the compounding swing account)"
                chip="DEFAULT"
                chipColor="default"
                config={ORACLE_DEFAULT_CONFIG_ROW}
                note="Nothing stored for this config key yet — shown from the code default (the compounding swing account: all-in of the whole wealth at a run's lowest-priced BUY pivot, all-out at its sell pivot, the net-negative swings not taken). The first Run Strategy persists the stored default row (ensure_default_config)."
                defaultExpanded
              />
            ) : (
              <ConfigCard
                label="Default (code default — all weights 1.0)"
                chip="DEFAULT"
                chipColor="default"
                config={NEUTRAL_DEFAULT_CONFIG_ROW}
                defaultExpanded={!data.trained.length}
              >
                {portfolio ? weightsOf : undefined}
              </ConfigCard>
            )}
            <Typography variant="subtitle2" sx={{ mb: 1 }}>
              Trained configs ({data.trained.length}) — latest is active
            </Typography>
            {data.trained.length === 0 && (
              <Alert severity="info">
                {oracle
                  ? "No trained rows yet — the oracle trainer writes one only when a model beats the production default on the test span. Click Train Model to replay every oracle model."
                  : "No trained rows yet — click Train Model to search the kernels; a completed training ships its kernels as one (runs recorded before 2026-12-16 wrote one only on an OOS gate pass — the run's verdict chip above says which)."}
              </Alert>
            )}
            {data.trained.map((t, i) => (
              <ConfigCard
                key={`${t.start_date}-${i}`}
                label={`Trained ${t.start_date ? fmtDate(t.start_date) : ""}`}
                chip={i === 0 ? "ACTIVE" : undefined}
                chipColor="primary"
                config={t}
                note={oracle && isSwingModelRow(t) ? SWING_MODEL_NOTE : undefined}
                defaultExpanded={i === 0 && !data.default && !portfolio}
              >
                {portfolio ? weightsOf : undefined}
              </ConfigCard>
            ))}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
