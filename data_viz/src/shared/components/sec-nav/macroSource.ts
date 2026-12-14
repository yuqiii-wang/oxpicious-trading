/**
 * MACRO_NAV_SOURCE — the ready-made themes source for the nav kit's
 * "macro" sec_type: the US + Global + CN Macro classification tree (L1
 * macro scope 美国宏观 / 全球宏观 / 中国宏观 → the asset class → the series
 * as items) off GET /api/macro/themes. Inactive series (no observation in
 * the trailing year) are hidden by the endpoint.
 *
 * A page opts into the macro scope with two lines — add "macro" to its
 * secTypes and this constant to its themesSources (the DEBT_NAV_SOURCE
 * pattern):
 *
 *   const THEMES_SOURCES = { index: {...}, debt: DEBT_NAV_SOURCE, macro: MACRO_NAV_SOURCE };
 *   <SecNavShell secTypes={["index", "debt", "macro"]} ... />
 *
 * A picked code is a macro series code (`ust`, `SPX`, `DXY`, `Au99.99`,
 * `GC`, `BTC`, `omo_rate`, `lpr_1y`, …) — the page branches on
 * `nav.secType === "macro"` to read it through the macro endpoints
 * (GET /api/macro | /api/usmacro*).
 *
 * The tree's own DataViz page is the Macro page (/dataviz/macro —
 * dataviz/features/macro/MacroPage.tsx): a single-scope shell over the
 * WHOLE tree in the kit's unscoped `allowAll` mode, whose regions.ts maps
 * the L1 / L2 / L3 selection to the panels of the US / Global / CN regions.
 *
 * The tree has no strategy column (every series is industry-primary) and
 * ignores the exchange filter — a macro series has no listing venue (the
 * nav hides its exchange row for this scope).
 */
import { invalidateCacheForPrefix, fetchMacroThemes } from "@/lib/api-client";
import type { SecNavThemesSource } from "./types";

export const MACRO_NAV_SOURCE: SecNavThemesSource = {
  themes: () => fetchMacroThemes(),
  strategyThemes: async () => [],
  invalidate: () => invalidateCacheForPrefix("/api/macro/themes"),
};
