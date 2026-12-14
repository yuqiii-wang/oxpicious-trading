/**
 * TrainConfigsDialog — "Model Configs (DB)" view of the Train Model split
 * button's dropdown.
 *
 * Reads strategy.algo_configs + the training runs via GET
 * /api/strategy/singleton/train-info and shows, for a portfolio strategy:
 *
 *   - TRAINING STEPS (TrainRunReport) — the latest run's steps (staged:
 *     Baselines → Stage A · Families → Stage B · History → Stage C ·
 *     Amplify → Stage D · Today → Grade → Ship gate; a pre-staged run: the
 *     flat sweep's Baselines → Sweep → Grade → Gate) and its gate verdict.
 *   - CONVOLUTION KERNELS (active) — the kernel set the NEXT Run Strategy
 *     blends with: the latest trained row's kernels, else the neutral
 *     kernel (the naive gate — every family 1.0 — history off; the code
 *     default). One row per active lag kernel (t-1..t-5) + the gate row
 *     with its shares + the amplification + the today kernels row (the
 *     valuation / risk / position confidence scalers — off until trained).
 *   - CHOICES — what a kernel weight may be (0 / 0.5 / 1 / 2), how the
 *     gate / history / amplify / nullify / today decision reads it.
 *   - FIXED PARAMS — the params every kernel set is graded at (never
 *     searched), then a collapsed raw-JSON block of the active params.
 *   - The config ROWS: DEFAULT (is_default = TRUE; the algo's
 *     DEFAULT_PARAMS on the reserved wide range — never overwritten) and
 *     the TRAINED rows (one per train date; the LATEST is the active config
 *     the loader picks — ORDER BY start_date DESC).
 *
 * A single-family / oracle strategy has no kernels to show (the trainer
 * needs at least two families) — the dialog says so and lists the rows.
 */
import { useEffect, useState } from "react";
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
import {
  fetchTrainInfo,
  type KernelPayload,
  type TrainConfigRow,
  type TrainInfoResponse,
} from "@/lib/api-client";
import { fmtDate, fmtDateTimeShanghai } from "@/shared/datetime";
import type { StrategySecType } from "@shared/types";
import { TrainingSteps } from "./TrainRunReport";
import {
  FIXED_PARAM_DEFAULTS,
  FIXED_PARAM_KEYS,
  KERNEL_INFO,
  KERNEL_LEVELS_TEXT,
  activeKernel,
  activeLagKernels,
  familiesOfStrategyName,
  gateWeightsOf,
  isNeutralKernel,
  isParamsRecord,
  parseKernel,
  sharesOf,
  fmtToday,
} from "./kernels";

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
  defaultExpanded,
}: {
  label: string;
  chip?: string;
  chipColor?: "default" | "primary" | "success" | "warning";
  config: TrainConfigRow;
  defaultExpanded?: boolean;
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
        <Box sx={{ px: 1.5, py: 1, maxHeight: 260, overflow: "auto" }}>
          <ParamsTable params={config.params} />
        </Box>
      )}
    </Box>
  );
}

// ---------------------------------------------------------------------------
//  The convolution kernels — the gate row + the active lag rows
// ---------------------------------------------------------------------------

interface KernelRow {
  label: string;
  cells: Record<string, string>;
  extra?: string;
}

const MONO = { fontFamily: "monospace" } as const;

function KernelTable({
  families,
  kernel,
}: {
  families: string[];
  kernel: KernelPayload;
}) {
  const gate = gateWeightsOf(kernel, families);
  const gateShares = sharesOf(gate);
  const lagKernels = activeLagKernels(kernel);
  const rows: KernelRow[] = [
    {
      label: "gate (t)",
      cells: Object.fromEntries(
        families.map((f) => [
          f,
          gate[f] === 0 ? "0 · off" : `${gate[f].toFixed(1)} (${(gateShares[f] * 100).toFixed(0)}%)`,
        ]),
      ),
      extra: "the ONLY action source — a zero score triggers nothing",
    },
    ...lagKernels.map((k) => ({
      label: `t-${k.lag}`,
      cells: Object.fromEntries(
        families.map((f) => [
          f,
          (k.weights[f] ?? 0) === 0 ? "—" : (k.weights[f] ?? 0).toFixed(1),
        ]),
      ),
      extra: "history — amplifies on agreement, never acts alone",
    })),
    ...(lagKernels.length === 0
      ? [{
          label: "t-1..t-5",
          cells: Object.fromEntries(families.map((f) => [f, "—"])),
          extra: "history OFF — the gate fires alone",
        }]
      : []),
    {
      label: "amplify",
      cells: Object.fromEntries(families.map((f) => [f, "×"])),
      extra: kernel.amplify.toFixed(1),
    },
    {
      // The today kernels are not per family — the note carries their
      // live weights, or says they are off (the untrained default).
      label: "today",
      cells: Object.fromEntries(families.map((f) => [f, "×"])),
      extra: fmtToday(kernel)
        ? `${fmtToday(kernel)} — scales a fired decision's confidence, never fires, never cancels`
        : "off — valuation / risk / position at weight 0",
    },
  ];
  return (
    <Table size="small" sx={{ "& th, & td": { px: 1, py: 0.4 }, width: "fit-content" }}>
      <TableHead>
        <TableRow>
          <TableCell>kernel</TableCell>
          {families.map((f) => (
            <TableCell key={f} align="center" sx={MONO}>{f}</TableCell>
          ))}
          <TableCell>note</TableCell>
        </TableRow>
      </TableHead>
      <TableBody>
        {rows.map((r) => (
          <TableRow key={r.label} hover>
            <TableCell sx={{ ...MONO, fontWeight: 600 }}>{r.label}</TableCell>
            {families.map((f) => (
              <TableCell
                key={f}
                align="center"
                sx={{
                  ...MONO,
                  fontWeight: r.cells[f].includes("off") ? 400 : 700,
                  color: r.cells[f] === "—" ? "text.disabled" : "primary.main",
                }}
              >
                {r.cells[f]}
              </TableCell>
            ))}
            <TableCell sx={{ ...MONO, color: "text.secondary" }}>{r.extra}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  );
}

/** The active kernel, the choices and the fixed params of one config key. */
function KernelSection({
  data,
  strategyName,
}: {
  data: TrainInfoResponse;
  strategyName: string;
}) {
  const trained = data.trained[0] ?? null;
  const families = familiesOfStrategyName(strategyName);
  const active = activeKernel(trained, strategyName);
  const kernel = active.kernel ?? { gate: {}, history: [], amplify: 1 };
  const neutral = isNeutralKernel(kernel);
  const activeParams = trained && isParamsRecord(trained.params)
    ? trained.params
    : data.default && isParamsRecord(data.default.params)
      ? data.default.params
      : {};

  const choiceRows: KeyValueRow[] = [
    { label: "Choices", value: `each kernel weight ∈ ${KERNEL_LEVELS_TEXT}` },
    {
      label: "Decision",
      value: "gate = Σ g_f·sig_f[t] decides whether a signal fires — |gate| ≥ the dust threshold (5); an agreeing history amplifies it (conf = clip(gate + amplify·hist, ±100)); a disagreeing gate nullifies the history and fires alone; a gate under the threshold triggers nothing, whatever the history or the today kernels say",
    },
    {
      label: "History",
      value: "five 1-D kernels, one per lag t-1..t-5 (the analysis tier's episode span) — the history may carry a value on any bar but never acts alone",
    },
    {
      label: "Today",
      value: "three today-only confidence scalers — valuation (cheap), risk (low) and position (a light book) encourage the BUY and discourage the SELL, the opposite states the other way; conf × (1 ± tilt), clamped to [threshold, 100] on the gate's side — a tilt never flips a side and never cancels a fired signal. Each weight moves in the same 4 levels; 0 = inert, the default until the trainer adopts it. The custom rules ride the gate as a today-only family — never a history lag input",
    },
    {
      label: "Neutral",
      value: "every gate weight 1.0, history off = the equal-weight blend — the production default and what an untrained portfolio runs",
    },
  ];
  const fixedRows: KeyValueRow[] = FIXED_PARAM_KEYS.map(({ key, note }) => {
    const stored = activeParams[key];
    const has = typeof stored === "number";
    return {
      label: key,
      value: `${fmtVal(has ? stored : FIXED_PARAM_DEFAULTS[key])}${has ? "" : " (default)"} — ${note}`,
    };
  });

  return (
    <Box sx={{ border: 1, borderColor: "divider", borderRadius: 1.5, px: 1.25, py: 1, mb: 1.5 }}>
      <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap", mb: 0.75 }}>
        <Typography variant="subtitle2">
          Convolution kernels (active)
          <InfoMark title={KERNEL_INFO.title} description={KERNEL_INFO.description} />
        </Typography>
        <Chip
          size="small"
          color={active.source === "trained" ? "primary" : "default"}
          variant={active.source === "trained" ? "filled" : "outlined"}
          label={neutral
            ? active.source === "trained" ? "neutral" : "neutral · default"
            : "trained"}
        />
        <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }}>
          {active.note}
        </Typography>
      </Box>
      <KernelTable families={families} kernel={kernel} />

      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1, mb: 0.25 }}>
        CHOICES
      </Typography>
      <KeyValueTable rows={choiceRows} />

      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1, mb: 0.25 }}>
        FIXED PARAMS — never searched
      </Typography>
      <KeyValueTable rows={fixedRows} />
      <RawJsonBlock params={activeParams} />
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

  // The steps strip reports the latest run when it is the kernel
  // trainer's; its evaluated kernels come with the same payload.
  const latest = data?.runs[0];
  const stepsRun = latest?.winner_kernel && parseKernel(latest.winner_kernel) ? latest : undefined;
  const stepsTrials = stepsRun && data?.trials_run_id === stepsRun.run_id
    ? data.trials
    : [];
  const portfolio = familiesOfStrategyName(strategyName).length >= 2;

  return (
    // xl (the Training Logs' width): the seven-tile step strip is one row
    // of equal tiles — at lg they narrowed to ~135 px each once Stage D
    // joined, at xl they keep the six-tile era's ~175 px.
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
            {portfolio ? (
              <>
                <Box sx={{ mb: 1.5 }}>
                  <TrainingSteps run={stepsRun} trials={stepsTrials} />
                </Box>
                <KernelSection data={data} strategyName={strategyName} />
              </>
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
                defaultExpanded={!data.trained.length}
              />
            ) : (
              <Alert severity="info" sx={{ mb: 1.5 }}>
                No default row yet — it is created by the first Run Strategy
                (ensure_default_config).
              </Alert>
            )}
            <Typography variant="subtitle2" sx={{ mb: 1 }}>
              Trained configs ({data.trained.length}) — latest is active
            </Typography>
            {data.trained.length === 0 && (
              <Alert severity="info">
                No trained rows yet — click Train Model to search the kernels.
              </Alert>
            )}
            {data.trained.map((t, i) => (
              <ConfigCard
                key={`${t.start_date}-${i}`}
                label={`Trained ${t.start_date ? fmtDate(t.start_date) : ""}`}
                chip={i === 0 ? "ACTIVE" : undefined}
                chipColor="primary"
                config={t}
                defaultExpanded={i === 0 && !data.default}
              />
            ))}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
