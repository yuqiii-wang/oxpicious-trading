/**
 * RunControls — the action bar for the singleton strategy page.
 *
 * Renders:
 *  - The MODE toggle (Signals | Oracle)
 *  - SignalTagsInput (data-driven analysis signal-family TAG selector;
 *    signals mode only)
 *  - RunHistorySelect (active/historical run selector)
 *  - Train Model SPLIT button (main = train + final run through the code
 *    trend with the finished model config params; signals mode trains the
 *    convolution kernels, Oracle mode replays every oracle model for the
 *    highest PNL / return — the oracle's OWN trainer; side down-triangle
 *    opens Model Configs (DB) / Training Logs)
 *  - Refresh button right after Train Model (reuses shared RefreshButton) —
 *    triggers the incremental strategy run (force=false, extending the
 *    live run in place for missing / changed dates)
 *  - Status alerts (submitted / running / error)
 *
 * Fault tolerance is PINNED at 10% (2026-11-17, user-directed) — no UI
 * control; the constant rides the page state (see SingletonStrategyPage).
 */
import {
  Alert,
  Box,
  Chip,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
} from "@mui/material";
import RefreshButton from "@/components/RefreshButton";
import { SignalTagsInput } from "../_common";
import { selectionToStrategyName, type StrategySelection } from "@/lib/api-client";
import type { StrategySecType, RunHistoryItem } from "@shared/types";
import { TrainSplitButton } from "./TrainSplitButton";
import { RunHistorySelect } from "./RunHistorySelect";

/** The strategy page's mode: the analysis signal families, or the
 *  hindsight oracle (strategy.factors_and_algos._oracle — only
 *  oracle pivot actions, replayed as a compounding swing account:
 *  all-in at a run's lowest-priced BUY pivot, all-out at its sell
 *  pivot, the net-negative swings skipped). */
export type StrategyMode = "signals" | "oracle";

const ORACLE_TRAIN_TITLE =
  "Replay every oracle model for the HIGHEST PNL / return (the oracle's own trainer — never the kernel trainer, never the signal families): the production default first — the compounding swing account, all-in of the whole wealth at a run's lowest-priced BUY pivot, all-out at its sell pivot, net-negative swings not taken — then every other model of the closed space (the account's variants, the positive fixed lots, the 192-point fixed-lot grade curve) → test grade → strict test ship gate vs the default (the default winning writes nothing), then run the code trend with the active model";

export interface RunControlsProps {
  searchCode: string;
  secType: StrategySecType;
  selection: StrategySelection;
  onSelectionChange: (s: StrategySelection) => void;
  /** The active mode (the page owns it; oracle forces the effective
   *  selection to ["oracle"] end-to-end). */
  mode: StrategyMode;
  onModeChange: (m: StrategyMode) => void;
  /** Recent runs for the current identity + the displayed one (null =
   *  latest/active); selecting a historical run displays it. */
  runHistory: RunHistoryItem[];
  selectedSeqId: number | null;
  onSelectRun: (seqId: number | null) => void;
  /** True while the incremental strategy run is in flight. */
  running: boolean;
  /** True when the status poll confirms the incremental run process is live. */
  remoteRunning: boolean;
  runError: string | null;
  /** Refresh button click — incremental strategy run (force=false),
   *  extending the live run in place for missing / changed dates. */
  onRunIncrementalClick: () => void;
  training: boolean;
  /** True when the status poll confirms the training process is live. */
  remoteTraining: boolean;
  trainError: string | null;
  onTrainClick: () => void;
  /** Optional policy guard disabling Run/Train (e.g. non-important stock). */
  runDisabled?: boolean;
  runDisabledReason?: string | null;
}

export function RunControls(props: RunControlsProps) {
  const {
    searchCode,
    secType,
    selection,
    onSelectionChange,
    mode,
    onModeChange,
    runHistory,
    selectedSeqId,
    onSelectRun,
    running,
    remoteRunning,
    runError,
    onRunIncrementalClick,
    training,
    remoteTraining,
    trainError,
    onTrainClick,
    runDisabled = false,
    runDisabledReason = null,
  } = props;

  const busy = running || training;
  const actionsDisabled = busy || runDisabled;
  const oracle = mode === "oracle";
  // Oracle mode HAS its own trainer (2026-12-15) — Train Model replays
  // every oracle model; only a single signal family has nothing to train.
  const trainNotApplicable = !oracle && selection.length < 2;
  const trainNotApplicableReason = trainNotApplicable
    ? "Select at least 2 signal families to train convolution kernels; use Refresh to run a single family"
    : undefined;

  return (
    <Box sx={{ display: "flex", alignItems: "center", gap: 2, flexWrap: "wrap" }}>
      <ToggleButtonGroup
        size="small"
        exclusive
        value={mode}
        onChange={(_e, v) => {
          if (v !== null) onModeChange(v as StrategyMode);
        }}
        disabled={busy}
        aria-label="strategy mode"
      >
        <ToggleButton value="signals">Signals</ToggleButton>
        <ToggleButton value="oracle">Oracle</ToggleButton>
      </ToggleButtonGroup>
      {oracle ? (
        <Tooltip
          title="Hindsight mode — replays ONLY the oracle's graded local min/max pivots (analysis.oracle_signals): buy at a local minimum, sell at a local maximum (one per side per 5-day window); each side speaks only at a GENUINE extreme of its own horizon — a buy passing the genuine-deep-min test (drawdown into the pivot from the prior 20 rows' high 5%+ — a genuine deep min always buys, even with a deeper min coming within 20d; a shallower min omits only when a materially deeper level is imminent), a sell only at a genuine high (no 5%+ fall from the prior 20 rows' ceiling, no close 5%+ above within the next 20 rows — a weak bounce or a soon-exceeded waypoint is not a high); each surviving pivot is graded 0-100 by its favorable move on EITHER side — 0.3 x the move into it + 0.7 x the move after it (each leg ramped 2% no-action floor / 10% full; both legs below the floor = not in the table); a NULL grade (unrealized frontier window) replays full size. The pivots are replayed as a COMPOUNDING SWING ACCOUNT (since 2026-12-15): an account starting at the start cash 100 goes all-in of its whole wealth at a run's lowest-priced buy pivot and all-out at its sell pivot — the profit compounds swing over swing — and a swing that loses after the fills and the fee is not taken, so the Annualized card is the account's true CAGR. Train Model replays every oracle model for the highest PNL / return (the oracle's own trainer). Perfect-foresight reference, not a tradable signal."
        >
          <Chip
            size="small"
            color="secondary"
            variant="outlined"
            label="oracle — hindsight pivots (compounding swing account)"
          />
        </Tooltip>
      ) : (
        <SignalTagsInput
          secType={secType}
          selection={selection}
          onChange={onSelectionChange}
          disabled={busy}
        />
      )}
      <RunHistorySelect
        runs={runHistory}
        selectedSeqId={selectedSeqId}
        onSelect={onSelectRun}
        disabled={busy}
        secType={secType}
      />
      <TrainSplitButton
        training={training}
        disabled={actionsDisabled}
        trainDisabled={trainNotApplicable}
        trainDisabledReason={trainNotApplicableReason}
        onTrainClick={onTrainClick}
        trainTitle={oracle ? ORACLE_TRAIN_TITLE : undefined}
        code={searchCode}
        secType={secType}
        strategyName={selectionToStrategyName(oracle ? ["oracle"] : selection)}
      />
      {/* Incremental strategy run — extends the code's live run in place
          (force=false, the daily task's mode) right after Train Model. */}
      <RefreshButton
        onClick={onRunIncrementalClick}
        loading={running}
        disabled={actionsDisabled}
        tooltip="Incremental strategy run — extend the live run in place for missing / changed dates"
        label="Refresh"
      />
      {runDisabled && runDisabledReason && (
        <Alert severity="warning" sx={{ py: 0 }}>
          {runDisabledReason}
        </Alert>
      )}
      {selectedSeqId != null && !running && !training && (
        <Alert severity="warning" sx={{ py: 0, flex: 1 }}>
          Viewing a historical run — pick “Latest” in the Run selector to return to the
          active one.
        </Alert>
      )}
      {runError && !running && (
        <Alert severity="error" sx={{ py: 0, flex: 1 }}>
          {runError}
        </Alert>
      )}
      {running && (
        <Alert severity="info" sx={{ py: 0, flex: 1 }}>
          {remoteRunning
            ? "Incremental run process running — extending the live run…"
            : "Incremental run submitted — extending the live run in backend… this may take a moment."}
        </Alert>
      )}
      {training && (
        <Alert severity="info" sx={{ py: 0, flex: 1 }}>
          {remoteTraining
            ? "Training process running (with final code-trend run) — waiting for it to finish…"
            : "Task submitted — training model and running code trend in backend… this may take a moment."}
        </Alert>
      )}
      {trainError && !training && (
        <Alert severity="error" sx={{ py: 0, flex: 1 }}>
          {trainError}
        </Alert>
      )}
    </Box>
  );
}
