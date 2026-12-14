/**
 * The Global region's panels for the Macro page's classification-nav
 * resolution (./regions.ts): each panel declares the classified macro
 * series it plots (`stats.macro_classification.code`, L1 `GLOBAL`
 * 全球宏观) — derived from the plot specs, where the plotted code IS the
 * classification code (never a second hand-typed copy).
 */
import { GLOBAL_SECTIONS } from "./plots";
import type { MacroPanelSpec } from "./types";

export const GLOBAL_MACRO_PANELS: readonly MacroPanelSpec[] = GLOBAL_SECTIONS.map(
  (section) => ({
    id: section.id,
    codes: section.plots.flatMap((plot) => plot.series.map((s) => s.code)),
  }),
);
