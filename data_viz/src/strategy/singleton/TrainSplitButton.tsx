/**
 * TrainSplitButton — the Train Model action as a SPLIT button:
 *
 *   [ ▶ Train Model | ▼ ]
 *
 *   - Main button: runs the selection's OWN trainer —
 *       signals mode: the kernel trainer — the HIERARCHICAL staged
 *         coordinate sweep (Stage A gate · the family dims, the
 *         individual custom rules and the co-fire dims → Stage B
 *         history · the descriptor tensor, 10 lag days × count / total /
 *         max × buy / sell → Stage C scaling: the amplification + the
 *         continuous dims — every dim a rule) → the WALK-FORWARD test
 *         (4 test blocks of 60 rows over the last 240 trading rows,
 *         each decided by the fold trained on the code's trailing
 *         lookback before its boundary — min 5y / max 8y, earlier rows
 *         forgotten — `--protocol split` the single-holdout rollback) →
 *         the decay-weighted walk grade → train gate (winner vs
 *         gate-only baseline on the stitched test book + the
 *         stationary-bootstrap CI over the test blocks — ADVISORY since
 *         2026-12-16: every completed training ships its kernels, the
 *         verdict rides as evidence);
 *       Oracle mode: the oracle's OWN trainer (`_oracle.train`, isolated
 *         from the kernel trainer and the signal families) — every model
 *         of the oracle's closed confidence space replayed once for the
 *         HIGHEST PNL / return (the compounding swing account is the
 *         production default) → test grade → strict test ship gate vs the
 *         default (Oracle mode keeps the single-holdout test — the
 *         walk-forward is the kernel trainer's protocol);
 *     then the final strategy
 *     run through the code trend with the finished active model config
 *     params (the newly shipped trained kernels — a no-op winner equal to
 *     the default kernel keeps the active config).
 *   - Side down-triangle button: opens a menu with
 *       "Model Configs (DB)…"   → TrainConfigsDialog (the active
 *                                 convolution kernels — the oracle's swing
 *                                 account in Oracle mode —, the choices, the
 *                                 training steps; the default + trained
 *                                 algo_configs rows).
 *       "Training Logs…"        → TrainLogsDialog (runs + each run's
 *                                 evaluated models).
 */
import { useRef, useState } from "react";
import {
  Button,
  ButtonGroup,
  CircularProgress,
  ListItemIcon,
  MenuItem,
  Menu,
  Tooltip,
} from "@mui/material";
import ArrowDropDownIcon from "@mui/icons-material/ArrowDropDown";
import ModelTrainingIcon from "@mui/icons-material/ModelTraining";
import TuneIcon from "@mui/icons-material/Tune";
import ListAltIcon from "@mui/icons-material/ListAlt";
import { TrainConfigsDialog } from "./TrainConfigsDialog";
import { TrainLogsDialog } from "./TrainLogsDialog";
import type { StrategySecType } from "@shared/types";

export interface TrainSplitButtonProps {
  training: boolean;
  disabled: boolean;
  /** Optional extra disable guard for the main Train button only (e.g.
   *  <2 signal families); the ▼ menu stays clickable. */
  trainDisabled?: boolean;
  trainDisabledReason?: string;
  /** The main button's hover title — what its trainer does. Omitted, the
   *  kernel trainer's (signals mode); Oracle mode passes its own trainer's
   *  words. */
  trainTitle?: string;
  onTrainClick: () => void;
  /** Context the dropdown dialogs query the DB with. */
  code: string;
  secType: StrategySecType;
  strategyName: string;
}

const DEFAULT_TRAIN_TITLE =
  "Train convolution kernels (Stage A gate · the family dims, the individual custom rules and the co-fire dims → Stage B history · the descriptor tensor: 10 lag days × count / total / max × buy / sell → Stage C scaling: amplification + the continuous dims, every dim a rule → walk-forward test: 4 test blocks of 60 rows over the last 240 trading rows, each decided by the fold trained on the trailing lookback before its boundary — min 5y / max 8y, earlier rows forgotten → decay-weighted walk grade & ship gate), then run the code trend with the finished model config params";

export function TrainSplitButton(props: TrainSplitButtonProps) {
  const {
    training,
    disabled,
    trainDisabled = false,
    trainDisabledReason,
    trainTitle,
    onTrainClick,
    code,
    secType,
    strategyName,
  } = props;
  const anchorRef = useRef<HTMLDivElement>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [configsOpen, setConfigsOpen] = useState(false);
  const [logsOpen, setLogsOpen] = useState(false);
  const mainDisabled = disabled || trainDisabled;
  const tooltipTitle =
    trainDisabled && trainDisabledReason
      ? trainDisabledReason
      : trainTitle ?? DEFAULT_TRAIN_TITLE;

  return (
    <>
      <ButtonGroup
        variant="contained"
        size="small"
        color="secondary"
        ref={anchorRef}
      >
        <Tooltip title={tooltipTitle} arrow>
          <span>
            <Button
              disabled={mainDisabled}
              startIcon={
                training ? <CircularProgress size={16} color="inherit" /> : <ModelTrainingIcon />
              }
              onClick={onTrainClick}
            >
              {training ? "Training…" : "Train Model"}
            </Button>
          </span>
        </Tooltip>
        <Button
          size="small"
          aria-label="Train Model options"
          title="Model configs (DB) & training logs"
          onClick={() => setMenuOpen(true)}
        >
          <ArrowDropDownIcon />
        </Button>
      </ButtonGroup>

      <Menu
        anchorEl={anchorRef.current}
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
        anchorOrigin={{ vertical: "bottom", horizontal: "left" }}
      >
        <MenuItem
          onClick={() => {
            setMenuOpen(false);
            setConfigsOpen(true);
          }}
        >
          <ListItemIcon>
            <TuneIcon fontSize="small" />
          </ListItemIcon>
          Model Configs (DB)…
        </MenuItem>
        <MenuItem
          onClick={() => {
            setMenuOpen(false);
            setLogsOpen(true);
          }}
        >
          <ListItemIcon>
            <ListAltIcon fontSize="small" />
          </ListItemIcon>
          Training Logs…
        </MenuItem>
      </Menu>

      <TrainConfigsDialog
        open={configsOpen}
        onClose={() => setConfigsOpen(false)}
        code={code}
        secType={secType}
        strategyName={strategyName}
      />
      <TrainLogsDialog
        open={logsOpen}
        onClose={() => setLogsOpen(false)}
        code={code}
        secType={secType}
        strategyName={strategyName}
      />
    </>
  );
}
