/**
 * TrainStepPanel — the per-step detail panels' shared chrome, used by the
 * Training Logs' every strip shape (the kernel trainer's staged / legacy
 * steps and the oracle trainer's four steps — TrainLogsDialog and
 * TrainLogsOracle). Lived inside TrainLogsDialog until the oracle's panels
 * needed it too (2026-12-15): one definition, two importers. Components
 * only (the trial-standing reader the chip renders on rides
 * trainingSteps.ruleKind).
 */
import { Chip, Stack, Typography } from "@mui/material";
import type { ReactNode } from "react";
import type { RuleKind } from "./trainingSteps";

/** One step panel's chrome: title, gray caption, content. */
export function StepPanel({
  title,
  caption,
  children,
}: {
  title: string;
  caption: ReactNode;
  children: ReactNode;
}) {
  return (
    <Stack spacing={0.75}>
      <Typography variant="subtitle2">{title}</Typography>
      <Typography variant="caption" color="text.secondary" component="div">
        {caption}
      </Typography>
      {children}
    </Stack>
  );
}

/** A trial's standing against the hard rule of its grade, as a chip
 *  (RuleKind — trainingSteps.ruleKind). */
export function RuleChip({ kind }: { kind: RuleKind }) {
  return (
    <Chip
      size="small"
      variant="outlined"
      color={kind === "ok" ? "success" : kind === "violated" ? "warning" : "default"}
      label={kind}
      sx={{ height: 18, "& .MuiChip-label": { px: 0.5, fontSize: 10 } }}
    />
  );
}
