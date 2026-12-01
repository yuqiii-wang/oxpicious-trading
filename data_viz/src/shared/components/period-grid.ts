/**
 * Shared period-column grid kit — the button-row arrangement the
 * sectioned analysis panels share (MaSpread's pair/roof-floor/streaks
 * rows, the Debt cards' control rows): one column per period so every
 * button row aligns vertically, plus the shared chip style.
 */
import type { CSSProperties } from "react";

/** Shared period-column grid — one column per period (5, 20, 60, 120,
 *  252, 504, 756, 1260) so every button row aligns vertically by
 *  period. Pair rows only fill the first 5 columns (their long MAs stop
 *  at 252); window rows span the full width (their 60d … 1260d buttons
 *  continue into the extra columns under their matching periods). */
export const PERIOD_GRID_SX: CSSProperties = {
  display: "grid",
  gridTemplateColumns: "repeat(8, minmax(0, 1fr))",
  gap: 0.75,
  alignItems: "center",
};

/** Shared Chip sx for every period button (pair chips + window
 *  buttons): fill its grid cell with a centered label, compact size. */
export const PERIOD_CHIP_SX: CSSProperties = {
  fontSize: "0.7rem",
  height: 24,
  width: "100%",
  display: "flex",
  justifyContent: "center",
};
