import { Box, LinearProgress, Tooltip } from "@mui/material";
import { fmtTimeShanghai } from "@/shared/datetime";

/**
 * A live child's REPORTED progress bar — the heartbeat row's Phase 4 up
 * channel (`monitor.service_heartbeat.progress_phase / progress_state /
 * progress_at`, decoded through the label index; 2026-11-21 control
 * unification). Renders nothing when the child never reported a phase —
 * the bar is a progress surface, not a decorative always-on widget.
 *
 * Unlike the chunk ledger's determinate bar (RepairProgress) there is no
 * denominator to read: the bar is INDETERMINATE — "where is it now"
 * (downloading / reading / writing), not "how much is left" — rendered
 * STATIC (2026-12-15, user-directed "remove animation from Progress from
 * orchestration UI"): the indeterminate keyframes are off, bar1 pinned to
 * a fixed partial segment, bar2 zero-width, so the bar reads "somewhere
 * in progress" without motion. `paused` tints it warning. The tooltip
 * carries the data: the phase, the state,
 * and when it was last reported (with the age) — a stale report against
 * a live heartbeat means the child sits in a long phase, not that it
 * died (its beat is the liveness signal).
 */
export interface HeartbeatProgressProps {
  /** The reported phase label — downloading | reading | writing. */
  phase: string | null;
  /** The reported state label — running | pausing | paused. */
  state: string | null;
  /** When the child last posted progress (ISO); null = never. */
  at: string | null;
  /** Seconds since that post (the board's poll-time age). */
  ageS?: number | null;
}

export default function HeartbeatProgress({
  phase,
  state,
  at,
  ageS = null,
}: HeartbeatProgressProps) {
  if (phase == null && state == null) {
    return null;
  }
  const paused = state === "paused" || state === "pausing";
  const tip = [
    phase != null ? `phase: ${phase}` : null,
    state != null ? `state: ${state}` : null,
    at != null
      ? `reported ${fmtTimeShanghai(at)}` +
        (ageS != null ? ` (${ageS}s ago)` : "")
      : null,
  ]
    .filter((line): line is string => line != null)
    .join("\n");
  return (
    <Tooltip title={tip} arrow>
      <Box sx={{ display: "flex", alignItems: "center", minWidth: 90 }}>
        <LinearProgress
          variant="indeterminate"
          color={paused ? "warning" : "info"}
          sx={{
            flexGrow: 1,
            height: 8,
            borderRadius: 1,
            // Static, no keyframe animation (2026-12-15): MUI's
            // indeterminate variant animates left/right — pin bar1 to a
            // fixed partial segment and zero-width bar2 off.
            "& .MuiLinearProgress-bar1Indeterminate": {
              animation: "none",
              left: 0,
              right: "40%",
            },
            "& .MuiLinearProgress-bar2Indeterminate": {
              animation: "none",
              left: 0,
              right: "100%",
            },
          }}
        />
      </Box>
    </Tooltip>
  );
}
