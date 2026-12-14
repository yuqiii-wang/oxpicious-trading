/**
 * The US region's panels for the Macro page's classification-nav
 * resolution (features/macro/regions.ts): each panel declares the
 * classified macro series it plots (`stats.macro_classification.code`,
 * L1 `US` 美国宏观) — the nav narrows the page by these codes, so the list
 * is the panels' own plot declaration and nothing else. Where the plotted
 * column IS the classification code the codes ride the palette's series
 * constants (never a second hand-typed copy); the treasury curve is ONE
 * classified series (`ust` 美国国债收益率曲线 — its tenors are columns).
 */
import {
  US_DOLLAR_SERIES,
  US_INDEX_SERIES,
  US_SHORT_RATE_SERIES,
} from "@/theme/chart-palette";
import type { MacroPanelSpec } from "../macro/types";

export const US_MACRO_PANELS: readonly MacroPanelSpec[] = [
  { id: "treasury", codes: ["ust"] },
  { id: "equity", codes: US_INDEX_SERIES.map((s) => s.col) },
  { id: "dollar", codes: US_DOLLAR_SERIES.map((s) => s.col) },
  { id: "rates", codes: US_SHORT_RATE_SERIES.map((s) => s.col) },
];
