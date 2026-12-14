/**
 * MA-Spread analysis page (default export).
 *
 * Thin wrapper over the shared codes-page shell
 * (@/analysis/pages/shared/SecCodesPageShell — 2026-09-29 extraction of the
 * layout the PE / Dividends / MA-Spread pages duplicated verbatim): the
 * shell owns the SecNavShell chrome (sec_type toggle · CodeSearchBar ·
 * Refresh + SecClassificationNav), the codes-list fetch, the
 * sector/industry vs strategy/theme filtering, and the pagination. This
 * page supplies only the UI strings, the MA-Spread endpoints, and the
 * per-code panel.
 *
 *   • Stack of MaSpreadPanel cards — one per code on the current page.
 *     Each panel renders (top → bottom):
 *       1. 9 pair chips arranged as a 2-row grid aligned by long MA (Price
 *          row + MA5 row). Clicking a chip selects the pair shown in the
 *          chart below.
 *       2. Two-curve chart (short + long MA) with green fill when short > long
 *          (growth) and red fill when short < long (decline).
 *       3. Latest-snapshot summary line for the selected pair (date, short,
 *          long, gap %).
 *       4. Date-range slider at the bottom of the plot (drives all 9 pairs —
 *          they share one date axis).
 *
 * 9 pairs (canonical order):
 *   Price/MA5, Price/MA20, Price/MA60, Price/MA120, Price/MA252,
 *   MA5/MA20, MA5/MA60, MA5/MA120, MA5/MA252
 *
 * Bond indices + bond ETFs (sector 债券) are ordinary index / ETF items
 * here — they moved back from the nav's debt scope 2026-11-29 (that scope
 * now navigates ChinaBond yield curves, which carry no MA-spread rows).
 */
import SecCodesPageShell from "@/analysis/pages/shared/SecCodesPageShell";
import { useDocs } from "@/shared/docs";
import { MACRO_NAV_SOURCE } from "@/shared/components/sec-nav";
import {
  fetchMovAveSpreadCodes,
  fetchMovAveSpreadThemes,
  fetchMovAveSpreadStrategyThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { MaSpreadSecType } from "@shared/types";
import type { SecNavThemesSource } from "@/shared/components/sec-nav";
import { PAGE_SIZE } from "./constants";
import { MaSpreadPanel } from "./MaSpreadPanel";

/** Nav trees endpoints per sec_type (all MA-Spread scoped). Industry
 *  renders the industry entities under their classification (sector →
 *  industry LEFT, strategy → theme RIGHT). Macro renders the US + Global
 *  + CN macro series tree off stats.macro_classification (MACRO_NAV_SOURCE —
 *  no strategy column, no exchange row). */
const THEMES_SOURCES: Record<MaSpreadSecType, SecNavThemesSource> = {
  etf: {
    themes: (exchange) => fetchMovAveSpreadThemes("etf", exchange),
    strategyThemes: (exchange) => fetchMovAveSpreadStrategyThemes("etf", exchange),
  },
  index: {
    themes: (exchange) => fetchMovAveSpreadThemes("index", exchange),
    strategyThemes: (exchange) => fetchMovAveSpreadStrategyThemes("index", exchange),
  },
  stock: {
    themes: (exchange) => fetchMovAveSpreadThemes("stock", exchange),
    strategyThemes: (exchange) => fetchMovAveSpreadStrategyThemes("stock", exchange),
  },
  industry: {
    themes: (exchange) => fetchMovAveSpreadThemes("industry", exchange),
    strategyThemes: (exchange) => fetchMovAveSpreadStrategyThemes("industry", exchange),
  },
  macro: MACRO_NAV_SOURCE,
};

export default function MaSpreadPage() {
  const docs = useDocs();
  return (
    <SecCodesPageShell
      title="MA-Spread"
      dataLabel="MA-Spread"
      backPath="/analysis/commons"
      backLabel="back to commons"
      subtitle={(headerLabel) => docs.text("ui.ma-spread.page", { label: headerLabel })}
      themesSources={THEMES_SOURCES}
      secTypes={["etf", "index", "stock", "industry", "macro"]}
      // All MA-Spread endpoints share the "/api/analysis/mov-ave-spread/" prefix.
      onInvalidateCache={() => invalidateCacheForPrefix("/api/analysis/mov-ave-spread/")}
      fetchCodes={(secType, exchange) => fetchMovAveSpreadCodes(secType, exchange)}
      emptyNoun="MA-Spread data"
      refreshTooltip="Refresh MA-Spread themes + codes + chart data (bypass cache)"
      errorPrefix="MA-Spread data"
      pageSize={PAGE_SIZE}
      renderCode={(c) => <MaSpreadPanel code={c.code} name={c.name} secType={c.secType} />}
    />
  );
}
