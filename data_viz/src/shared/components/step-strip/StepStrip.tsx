/**
 * StepStrip — an ordered chain of steps as ONE row of tiles joined by
 * arrows: every tile carries a step tag, its link line (what the step
 * takes → produces), the step's headline value and a few detail lines.
 * The shared home of the "sequence of stages" layout — the Macro page's
 * transmission chain (OPEN → SESSION → CLOSE → NEXT DAY) and the
 * strategy trainer's five steps (Search → Top-K → Kelly → Grade → Gate).
 *
 * The tiles sit in ONE row — a chain is a sequence, and a wrapped arrow
 * would point at nothing; callers keep the tiles short enough for their
 * container and give a narrow container fewer, wider tiles. A tile's
 * optional `info` renders the shared InfoMark beside its step tag (the
 * popover explains what the step does).
 *
 * Optional `onStepSelect` makes the tiles CLICKABLE — the selection strip
 * behind a per-step detail panel (the training logs' five steps): the
 * clicked tile's `step` tag is handed back, `selectedStep` highlights the
 * selected tile. Without the handler the strip renders exactly as before.
 */
import type { ReactNode } from "react";
import { Box, Typography } from "@mui/material";
import { InfoMark } from "@/shared/components/description/InfoMark";

export interface StepTile {
  /** The step's short tag (e.g. "OPEN", "1 · Search"). */
  readonly step: string;
  /** What the step takes and produces — the line after the tag. */
  readonly link: string;
  /** The step's outcome value. */
  readonly headline: ReactNode;
  /** The step's supporting lines (each one must be unique — they key
   *  the lines). */
  readonly detail: readonly ReactNode[];
  /** Optional "what does this step do" popover beside the step tag. */
  readonly info?: { readonly title: string; readonly description: string };
}

export default function StepStrip({
  tiles,
  selectedStep,
  onStepSelect,
}: {
  tiles: readonly StepTile[];
  /** The selected tile's step tag — none highlighted when omitted. */
  selectedStep?: string;
  /** Click handler — when given, every tile is clickable and hoverable. */
  onStepSelect?: (step: string) => void;
}) {
  // tile, arrow, tile, … — one 1fr track per tile, an auto track per arrow.
  const columns = tiles
    .flatMap((_, i) => (i > 0 ? ["auto", "1fr"] : ["1fr"]))
    .join(" ");
  return (
    <Box
      sx={{
        display: "grid",
        gridTemplateColumns: columns,
        alignItems: "stretch",
        columnGap: 0.75,
      }}
    >
      {tiles.map((t, i) => (
        <Box key={t.step} sx={{ display: "contents" }}>
          {i > 0 && (
            <Box
              sx={{
                display: "flex",
                alignItems: "center",
                color: "text.disabled",
                fontSize: "1.15rem",
                userSelect: "none",
              }}
            >
              →
            </Box>
          )}
          <Box
            onClick={onStepSelect ? () => onStepSelect(t.step) : undefined}
            sx={{
              minWidth: 0,
              border: "1px solid",
              borderColor: selectedStep === t.step ? "primary.main" : "divider",
              bgcolor: selectedStep === t.step ? "action.selected" : "transparent",
              borderRadius: 1,
              px: 1.25,
              py: 0.75,
              ...(onStepSelect && {
                cursor: "pointer",
                userSelect: "none",
                "&:hover": {
                  borderColor: selectedStep === t.step ? "primary.main" : "primary.light",
                },
              }),
            }}
          >
            <Box sx={{ display: "flex", alignItems: "baseline", gap: 0.75, flexWrap: "wrap" }}>
              <Typography
                variant="caption"
                sx={{ fontWeight: 700, fontSize: "0.72rem", letterSpacing: "0.06em" }}
              >
                {t.step}
                {t.info && <InfoMark title={t.info.title} description={t.info.description} />}
              </Typography>
              <Typography variant="caption" color="text.secondary" sx={{ fontSize: "0.7rem" }}>
                {t.link}
              </Typography>
            </Box>
            <Typography sx={{ fontSize: "0.95rem", fontWeight: 600, lineHeight: 1.35 }}>
              {t.headline}
            </Typography>
            {t.detail.map((line, li) => (
              <Typography
                key={li}
                variant="caption"
                component="div"
                color="text.secondary"
                sx={{ fontSize: "0.7rem", lineHeight: 1.45 }}
              >
                {line}
              </Typography>
            ))}
          </Box>
        </Box>
      ))}
    </Box>
  );
}
