/**
 * News Text States — the state chips row: the four readings of the latest
 * day (regime / mood / coverage / mapping, derived in textStates.ts), each
 * chip carrying the evidence it rests on in its tooltip. The readout
 * always speaks for the LATEST day the panel covers.
 */
import { Box, Chip, Tooltip, Typography } from "@mui/material";
import type { MappingChip, TextStates } from "./textStates";

export function StateChipsRow({
  states,
  mapping,
}: {
  states: TextStates;
  mapping: MappingChip | null;
}) {
  return (
    <Box sx={{ display: "flex", alignItems: "center", gap: 1, flexWrap: "wrap" }}>
      {states.regime != null && (
        <Tooltip title={states.regime.detail}>
          <Chip
            size="small"
            variant="outlined"
            color={states.regime.severity}
            label={states.regime.label}
          />
        </Tooltip>
      )}
      <Tooltip title={states.moodDetail}>
        <Chip
          size="small"
          color={states.moodSeverity}
          label={states.moodLabel}
        />
      </Tooltip>
      <Tooltip title={states.coverage.detail}>
        <Chip
          size="small"
          variant="outlined"
          color={states.coverage.severity}
          label={states.coverage.label}
        />
      </Tooltip>
      {mapping != null && (
        <Tooltip title={mapping.detail}>
          <Chip
            size="small"
            variant="outlined"
            color="secondary"
            label={mapping.label}
          />
        </Tooltip>
      )}
      {states.behind > 0 && states.latest?.date != null && (
        <Tooltip
          title={`The index has ${states.behind} trading day(s) beyond the panel's last day (${states.latest.date}) — the news coverage that feeds the panel has not caught up yet. The readout above speaks for ${states.latest.date}.`}
        >
          <Chip
            size="small"
            variant="outlined"
            color="warning"
            label={`Panel ${states.behind}d behind the index`}
          />
        </Tooltip>
      )}
      {states.latest?.date != null && (
        <Typography variant="caption" color="text.secondary">
          as of {states.latest.date}
        </Typography>
      )}
    </Box>
  );
}
