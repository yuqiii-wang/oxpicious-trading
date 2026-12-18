/**
 * kernelCells — the Model Configs weight tables' shared primitives (the
 * BY KERNEL AND DIMENSION design, TrainConfigsDialog) and the surfaces
 * that copy that decomposition design — the Forecast page's constituent
 * factors (2026-12-15).
 *
 * The look: compact monospace cells (MONO + CELL on every th/td), a
 * weight as its PLAIN NUMBER — 0 muted (regular weight, text.disabled),
 * a weight that counts bold primary.main (WeightCell) — and a block
 * heading that is its title alone (BlockHead). The numbers stay the
 * data; what a kernel or a dim means rides a tooltip, never the table.
 */
import { TableCell, Typography } from "@mui/material";

export const MONO = { fontFamily: "monospace" } as const;

export const CELL = {
  px: 1,
  py: 0.4,
} as const;

/** A weight without trailing zeros ("1", "0.5", "1.25") — mirrors
 *  ./kernels.ts fmtLevel (kept local: the kit never imports a page
 *  dir). */
const fmtWeight = (w: number): string => String(Number(w.toFixed(2)));

/** A weight cell — the plain number; 0 muted, a weight that counts bold. */
export function WeightCell({ w }: { w: number }) {
  const off = Math.abs(w) < 1e-9;
  return (
    <TableCell
      align="right"
      sx={{ ...MONO, ...CELL, fontWeight: off ? 400 : 700, color: off ? "text.disabled" : "primary.main", whiteSpace: "nowrap" }}
    >
      {fmtWeight(w)}
    </TableCell>
  );
}

/** One block's heading — its title alone. */
export function BlockHead({ title }: { title: string }) {
  return (
    <Typography variant="caption" sx={{ fontWeight: 700, display: "block", mt: 1.25, mb: 0.25 }}>
      {title}
    </Typography>
  );
}
