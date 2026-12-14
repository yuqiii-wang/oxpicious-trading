/**
 * TrainSplitButton — the Train Model action as a SPLIT button:
 *
 *   [ ▶ Train Model | ▼ ]
 *
 *   - Main button: runs the kernel trainer — the HIERARCHICAL staged
 *     coordinate sweep (Stage A gate · families incl. custom → Stage B
 *     history → Stage C amplify → Stage D today kernels: valuation / risk /
 *     position) → out-of-sample grade → train gate (winner vs gate-only
 *     baseline on untouched OOS span + block-bootstrap CI) → final strategy
 *     run through the code trend with the finished active model config
 *     params (newly shipped trained kernels on PASS, retained active config
 *     on FAIL).
 *   - Side down-triangle button: opens a menu with
 *       "Model Configs (DB)…"   → TrainConfigsDialog (the active
 *                                 convolution kernels, the choices, the
 *                                 training steps; the default + trained
 *                                 algo_configs rows).
 *       "Training Logs…"        → TrainLogsDialog (runs + each run's
 *                                 evaluated kernels).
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
   *  oracle mode or <2 signal families); the ▼ menu stays clickable. */
  trainDisabled?: boolean;
  trainDisabledReason?: string;
  onTrainClick: () => void;
  /** Context the dropdown dialogs query the DB with. */
  code: string;
  secType: StrategySecType;
  strategyName: string;
}

const DEFAULT_TRAIN_TITLE =
  "Train convolution kernels (Stage A gate incl. custom → Stage B history → Stage C amplify → Stage D valuation/risk/position today kernels → OOS grade & ship gate), then run the code trend with the finished model config params";

export function TrainSplitButton(props: TrainSplitButtonProps) {
  const {
    training,
    disabled,
    trainDisabled = false,
    trainDisabledReason,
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
      : DEFAULT_TRAIN_TITLE;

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
