/**
 * tooltipSections — the shared tooltip HOUSE of the code-trend tooltip
 * family (user-directed 2026-12-17: "refactor the tooltip to as complex
 * that can house multiple tables same UI style as model config trigger,
 * also update for trend signal hover as well"): one visual grammar any
 * tooltip of the family composes its SECTIONS (tables) from — a bold
 * section title, then label-led data lines and aligned cell rows, the
 * ModelConfigTrigger's line style (fontSize 11 · bold labels · side
 * colors from the palette).
 *
 * Plain host elements + inline styles only — the SAME node rides an
 * ECharts html tooltip (renderReactElement handles function components
 * and inline styles) and an MUI Tooltip title alike; never MUI
 * components (their sx classes do not survive the html renderer).
 */

import type { ReactNode } from "react";

/** The house line style — every section line rides it. Lines RETURN and
 *  stay inside the parent tooltip box: the ECharts tooltip container
 *  hard-codes `white-space: nowrap` (the overflow the user reported),
 *  so every line restores normal wrapping and breaks long unspaced
 *  tokens (the config dims' `risk.roof_floor_gap.…×0.5` names) at the
 *  card's max width. */
const LINE_STYLE = {
  fontSize: 11,
  lineHeight: 1.55,
  whiteSpace: "normal" as const,
  overflowWrap: "anywhere" as const,
};

/** A section TITLE — the bold small-caps label that opens one table of
 *  the house ("OHLCV", "Signals", "Model config trigger"). `tone` tints
 *  it (side colors / muted); `size` lifts it above the section's body
 *  text (the model-config trigger's parent header at 12 over the 11
 *  body — the house's size hierarchy); default 10. */
export function TooltipSectionTitle({
  children,
  tone,
  size = 10,
}: {
  children: ReactNode;
  tone?: string;
  size?: number;
}) {
  return (
    <div style={{ ...LINE_STYLE, marginTop: 4 }}>
      <span style={{ fontWeight: 700, color: tone, textTransform: "uppercase", letterSpacing: 0.4, fontSize: size }}>
        {children}
      </span>
    </div>
  );
}

/** One data line — an optional bold label ("gate ≥ 5:", "history:") and
 *  its content; the ModelConfigTrigger line exactly. `labelSize` lifts
 *  the KERNEL NAME above the content (the trigger's labels at 12 over
 *  the 11 body — the house's size hierarchy); default = the body size. */
export function TooltipLine({
  label,
  labelSize,
  children,
}: {
  label?: ReactNode;
  labelSize?: number;
  children?: ReactNode;
}) {
  return (
    <div style={LINE_STYLE}>
      {label != null && (
        <span style={{ fontWeight: 700, ...(labelSize != null ? { fontSize: labelSize } : {}) }}>
          {label}
        </span>
      )}
      {children}
    </div>
  );
}

/** A wrapping CELL ROW — the inline cell group of a table line (the
 *  OHLCV table's O/H/L/C cells). */
export function TooltipCells({ children }: { children: ReactNode }) {
  return (
    <div style={{ ...LINE_STYLE, display: "flex", flexWrap: "wrap", gap: "2px 10px" }}>
      {children}
    </div>
  );
}

/** One aligned cell ROW of a section's table — the cells sit on one
 *  flex line; `widths` pin the non-fluid cells ("table" alignment). The
 *  row WRAPS when the cells exceed the card width (contained, never
 *  clipped). */
export function TooltipRow({
  cells,
  widths,
  gap = 8,
}: {
  cells: ReactNode[];
  widths?: string[];
  gap?: number;
}) {
  return (
    <div style={{ ...LINE_STYLE, display: "flex", alignItems: "baseline", flexWrap: "wrap", gap }}>
      {cells.map((cell, i) => (
        <span
          key={i}
          style={
            widths?.[i] && widths[i] !== "auto"
              ? { width: widths[i], flexShrink: 0, overflowWrap: "anywhere" }
              : undefined
          }
        >
          {cell}
        </span>
      ))}
    </div>
  );
}

/** The CARD wrapper a MUI Tooltip title composes its sections into —
 *  the width bounds + vertical padding; an ECharts html tooltip wraps
 *  itself and needs no card. */
export function TooltipCard({
  children,
  minWidth = 280,
  maxWidth = 360,
}: {
  children: ReactNode;
  minWidth?: number;
  maxWidth?: number;
}) {
  return (
    <div style={{ minWidth, maxWidth, padding: "4px 0" }}>
      {children}
    </div>
  );
}
