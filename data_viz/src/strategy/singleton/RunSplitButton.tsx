/**
 * RunSplitButton — the Run Strategy action as a SPLIT button:
 *
 *   [ ▶ Run Strategy | ▼ ]
 *
 *   - Main button: the FULL run (unchanged behaviour) — the PK pre-check
 *     (a fresh existing run asks for confirmation), then the force
 *     rebuild of the code's run.
 *   - Side down-triangle button: opens a menu with
 *       "Run — incremental only"  → the code's live run extended in
 *                                 place (strategy._common.incremental,
 *                                 POST /singleton/run?force=false): only
 *                                 missing / changed dates are written —
 *                                 the nightly job's default mode. No
 *                                 rebuild, no re-run confirmation; a
 *                                 code with no live run yet gets it built.
 */
import { useRef, useState } from "react";
import {
  Button,
  ButtonGroup,
  CircularProgress,
  ListItemIcon,
  ListItemText,
  Menu,
  MenuItem,
} from "@mui/material";
import ArrowDropDownIcon from "@mui/icons-material/ArrowDropDown";
import PlayArrowIcon from "@mui/icons-material/PlayArrow";
import UpdateIcon from "@mui/icons-material/Update";

export interface RunSplitButtonProps {
  /** True while the run is in flight (submit or the status poll's
   *  live process) — the main button spins. */
  running: boolean;
  /** True while the PK pre-check is in flight ("Checking…"). */
  checkingPk: boolean;
  /** The page's busy flag (a run or a training in flight): disables
   *  the main button and the menu item — the arrow itself stays
   *  clickable, like TrainSplitButton's. */
  disabled: boolean;
  onRunClick: () => void;
  onRunIncrementalClick: () => void;
}

export function RunSplitButton(props: RunSplitButtonProps) {
  const { running, checkingPk, disabled, onRunClick, onRunIncrementalClick } = props;
  const anchorRef = useRef<HTMLDivElement>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <>
      <ButtonGroup
        variant="contained"
        size="small"
        color="primary"
        ref={anchorRef}
      >
        <Button
          disabled={disabled || checkingPk}
          startIcon={
            running || checkingPk
              ? <CircularProgress size={16} color="inherit" />
              : <PlayArrowIcon />
          }
          onClick={onRunClick}
          title="Full run — recomputes the code's whole backtest and rebuilds its run (--force); a fresh existing run asks for confirmation first"
        >
          {running ? "Running…" : checkingPk ? "Checking…" : "Run Strategy"}
        </Button>
        <Button
          size="small"
          aria-label="Run Strategy options"
          title="More ways to run"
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
          disabled={disabled}
          onClick={() => {
            setMenuOpen(false);
            onRunIncrementalClick();
          }}
        >
          <ListItemIcon>
            <UpdateIcon fontSize="small" />
          </ListItemIcon>
          <ListItemText
            primary="Run — incremental only"
            secondary="Extend the code's live run in place — only missing / changed dates are written (the nightly job's default mode); no rebuild, no re-run confirmation"
            secondaryTypographyProps={{ sx: { maxWidth: 420, whiteSpace: "normal" } }}
          />
        </MenuItem>
      </Menu>
    </>
  );
}
