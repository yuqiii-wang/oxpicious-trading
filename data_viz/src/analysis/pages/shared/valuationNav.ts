/**
 * Shared nav/codes API wiring for the valuation-universe pages (PE +
 * Dividends). Both pages render over SecCodesPageShell with the SAME
 * (sec_type, code) universe — analysis.pe ∪ analysis.dividends, built
 * together by analysis.pe_and_dividends — so the themes sources, the codes
 * fetcher, and the refresh cache invalidation are defined ONCE here
 * (2026-09-29; previously each page duplicated an identical THEMES_SOURCES
 * block pointing at the pe-named endpoints).
 *
 * The Debt tab's Equity-Bond Premium page reuses the index themes source
 * too: its premium is computed from analysis.pe, so the valuation tree is
 * the nav universe of indices it can compare against bonds.
 *
 * The nav's "debt" mode (ChinaBond yield curves) is not offered here: a
 * curve has no PE / dividend rows. Bond SECURITIES (sector 债券) ride as
 * ordinary etf / index items.
 */
import type { SecNavThemesSource, SecNavSecType } from "@/shared/components/sec-nav";
import type { PageSecType } from "@/analysis/pages/shared/SecCodesPageShell";
import {
  fetchValuationCodes,
  fetchValuationThemes,
  fetchValuationStrategyThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";

/** Nav trees endpoints per sec_type — the shared valuation universe.
 *  ("all" and "debt" have no entry: "all" renders the locked exchange row
 *  only, "debt" is the yield-curve mode; "text" is not offered — the
 *  valuation pages list only the security universes, hence Partial.) */
export const VALUATION_THEMES_SOURCES: Partial<
  Record<SecNavSecType, SecNavThemesSource>
> = {
  etf: {
    themes: (exchange) => fetchValuationThemes("etf", exchange),
    strategyThemes: (exchange) => fetchValuationStrategyThemes("etf", exchange),
  },
  index: {
    themes: (exchange) => fetchValuationThemes("index", exchange),
    strategyThemes: (exchange) => fetchValuationStrategyThemes("index", exchange),
  },
  stock: {
    themes: (exchange) => fetchValuationThemes("stock", exchange),
    strategyThemes: (exchange) => fetchValuationStrategyThemes("stock", exchange),
  },
  // Industry: flat tree (no classification above the industry entity) +
  // empty strategy column — handled service-side.
  industry: {
    themes: (exchange) => fetchValuationThemes("industry", exchange),
    strategyThemes: (exchange) => fetchValuationStrategyThemes("industry", exchange),
  },
};

/** Codes fetcher for SecCodesPageShell — /api/analysis/valuation/codes.
 *  ("all", "debt", "text", "macro", "entity" and "exchange" never reach
 *  here — the valuation pages' toggles don't offer them; macro is
 *  type-legal on PageSecType since the MA-Spread page serves it.) */
export function fetchValuationPageCodes(
  secType: PageSecType,
  exchange: string | null,
) {
  return fetchValuationCodes(
    secType as Exclude<
      SecNavSecType,
      | "all"
      | "debt"
      | "text"
      | "macro"
      | "entity"
      | "options"
      | "margin"
      | "futures"
      | "exchange"
    >,
    exchange,
  );
}

/** Refresh invalidation — drop the cached valuation-universe responses. */
export function invalidateValuationCache(): void {
  invalidateCacheForPrefix("/api/analysis/valuation/");
}
