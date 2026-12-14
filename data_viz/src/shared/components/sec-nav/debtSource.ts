/**
 * DEBT_NAV_SOURCE — the ready-made themes source for the nav kit's "debt"
 * sec_type: the ChinaBond yield-curve classification tree (L1 sector
 * 中债收益率曲线 → the curve families → the curves as items) off
 * GET /api/analysis/debt/themes.
 *
 * A page opts into the debt scope with two lines — add "debt" to its
 * secTypes and this constant to its themesSources:
 *
 *   const THEMES_SOURCES = { etf: {...}, index: {...}, stock: {...}, debt: DEBT_NAV_SOURCE };
 *   <SecNavShell secTypes={["etf", "index", "stock", "debt"]} ... />
 *
 * A picked code is a curve key (`cgb`, `mtn_aaa`, …) read through the debt
 * endpoints — the page branches on `nav.secType === "debt"` for it.
 *
 * The tree has no strategy column (every curve is industry-primary) and
 * ignores the exchange filter — a yield curve has no listing venue (the
 * nav hides its exchange row for this scope).
 */
import { invalidateCacheForPrefix, fetchDebtThemes } from "@/lib/api-client";
import type { SecNavThemesSource } from "./types";

export const DEBT_NAV_SOURCE: SecNavThemesSource = {
  themes: () => fetchDebtThemes(),
  strategyThemes: async () => [],
  invalidate: () => invalidateCacheForPrefix("/api/analysis/debt/themes"),
};

/** Default tenor pick for every debt-curve plot: prefer the composite
 *  `long` (> 1Y) mean where published, else `all` (e.g. NCDs that have
 *  no > 1Y tenors), else the curve's legacy headline tenors / first. */
export function defaultDebtTenor(tenors: readonly string[]): string | null {
  for (const pref of ["long", "all", "10y", "3y", "1y"]) {
    if (tenors.includes(pref)) return pref;
  }
  return tenors[0] ?? null;
}
