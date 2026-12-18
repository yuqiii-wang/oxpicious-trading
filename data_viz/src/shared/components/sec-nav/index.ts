/**
 * sec-nav — shared analysis classification-nav kit.
 *
 * Extracts the classification-nav box + its state that every analysis page
 * used to duplicate into one shared hook + shell:
 *   • useSecNav     — nav state, trees loading, search resolution, handlers
 *   • SecNavShell   — header (search · refresh) + nav + loading/error; the
 *     sec-type toggle lives INSIDE the nav's Scope row (2026-11-30)
 *   • DEBT_NAV_SOURCE — the "debt" sec_type's themes source (the ChinaBond
 *     yield-curve tree)
 */
export { default as SecNavShell } from "./SecNavShell";
export { useSecNav } from "./useSecNav";
export { DEBT_NAV_SOURCE, defaultDebtTenor } from "./debtSource";
export { MACRO_NAV_SOURCE } from "./macroSource";
export { NEWS_NAV_SOURCE } from "./newsSource";
export {
  ENTITY_NAV_SOURCE,
  ENTITY_MIN_SECURITIES_ALL,
  entityNavSource,
} from "./entitySource";
export { createOptionsThemesSource } from "./optionsThemesSource";
export {
  createFuturesThemesSource,
  venueForFuturesProduct,
} from "./futuresThemesSource";
export { createMarginThemesSource } from "./marginThemesSource";
export type {
  SecNavSecType,
  SecNavState,
  SecNavThemesSource,
  UseSecNavOptions,
} from "./types";
