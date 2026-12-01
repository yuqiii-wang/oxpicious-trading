/**
 * The Debt pages' classification-nav scopes — the nav kit's CODE SCOPE
 * (useSecNav's isCodeAllowed; 2026-11-29, user-directed).
 *
 * DEBT-EQUITY pages (Equity-Bond Premium, Stock-Bond See-Saw): "for ui
 * classification nav … only broadmarket indexes are included, disable
 * other index". The scope is the broad-market FLAGSHIP indices — the
 * repo's benchmark_broadmarket tag (宽基基准: 上证指数 / 上证50 / 沪深300 /
 * 科创50 / 深证成指 / 创业板指) — read off GET /api/analysis/debt/themes/
 * broad-market-flagships, never a mirrored list: a data-defined set (the
 * conventions skill's "Run scope" — a narrower CONSUMER scope is passed,
 * never a constant), and the same tag the hedge_pairs DEBT scope's
 * equity-leg universe resolves from. A consumer's slice only — it never
 * narrows what the tables hold (the pipeline builds both per-index
 * tables for every index).
 * Every other index chip in the page's tree renders disabled; a typed /
 * jumped out-of-scope code is refused.
 *
 * DEBT-ONLY pages (Yield Streaks, Treasury-Curve PCA, Carry & Roll-down,
 * NCD vs Policy Rates, CN–US Spread): "if it is just for debt itself
 * analysis not equity included, should all add classification nav on debt
 * mode" — each page carries the debt scope's nav (the ChinaBond
 * yield-curve tree, DEBT_NAV_SOURCE — the Yield Curves page's). Its scope is the
 * curve(s) the analysis actually READS: the pick drives the series where
 * the page is per-curve (Yield Streaks: the curve; NCD: the rating curve
 * in focus), and on the whole-curve pages (PCA, Carry, CN–US) it names
 * the one curve the analysis is defined on. Curves outside the scope
 * render disabled with the reason.
 */
import { useCallback } from "react";
import { useChartData } from "@/shared/charts/base-chart";
import { fetchDebtBroadMarketFlagships, invalidateCacheForPrefix } from "@/lib/api-client";
import { useSecNav, DEBT_NAV_SOURCE, type SecNavState } from "@/shared/components/sec-nav";
import { DEBT_ANALYTICS_API_PREFIX } from "./constants";

/** The disabled chip's tooltip / a search refusal's lead-in on the
 *  debt-equity pages. */
export const BROAD_MARKET_SCOPE_MESSAGE =
  "Only the broad-market benchmark indices (宽基基准 — 上证指数 / 上证50 / 沪深300 / 科创50 / 深证成指 / 创业板指) are in scope for this analysis";

/** Suffix-insensitive code key (000001.SS ≙ 000001) — a typed suffixed
 *  form and the tree's bare item test the same. */
function bareCode(code: string): string {
  return code.toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/, "");
}

export interface DebtEquityScope {
  /** The nav's code gate — FALSE for every code until the scope has
   *  loaded (the chips stay disabled rather than briefly selectable). */
  isCodeAllowed: (code: string) => boolean;
  loading: boolean;
  error: string | null;
}

/** The debt-equity pages' nav scope: the broad-market flagship indices. */
export function useDebtEquityScope(refreshKey: number): DebtEquityScope {
  const { data, loading, error } = useChartData(
    fetchDebtBroadMarketFlagships,
    [refreshKey],
  );
  const isCodeAllowed = useCallback(
    (code: string): boolean => data?.items.some((it) => bareCode(it.code) === bareCode(code)) ?? false,
    [data],
  );
  return { isCodeAllowed, loading, error };
}

/** The treasury curve's key (static.debt_classification.code) — the one
 *  curve the PCA, the carry and the CN–US analyses are defined on. */
export const CGB_CURVE = "cgb";

/** The disabled chip's tooltip / a search refusal's lead-in on the pages
 *  defined on the treasury curve alone (PCA, Carry, CN–US). */
export const CGB_SCOPE_MESSAGE =
  "This analysis is defined on the treasury curve only (国债 — the CGB yield curve)";

/** The disabled chip's tooltip / a search refusal's lead-in on the NCD
 *  vs policy-rate page. */
export const NCD_SCOPE_MESSAGE =
  "This analysis reads the 1Y NCD curves only (同业存单 — AAA / AA+ / AA)";

/** The disabled chip's tooltip / a search refusal's lead-in on the Yield
 *  Streaks page: `code` is the refused curve key. */
export const STREAK_SCOPE_MESSAGE =
  "No band-break streaks are built for this curve (analysis.debt_yield_streaks)";

/** The 1Y NCD rating curves the NCD-vs-policy-rate page reads, in rating
 *  order high → low (the chart rows' AAA / AA+ / AA). */
export const NCD_CURVES: ReadonlyArray<{ code: string; label: string }> = [
  { code: "ncd_aaa", label: "AAA" },
  { code: "ncd_aa_plus", label: "AA+" },
  { code: "ncd_aa", label: "AA" },
];

/** A fixed curve scope: the listed curve keys alone. */
export function curveScope(curves: ReadonlyArray<string>): (code: string) => boolean {
  const set = new Set(curves);
  return (code: string): boolean => set.has(code);
}

/** The debt-only pages' nav: the debt scope's yield-curve tree over the
 *  page's curve scope. The page's panel data rides the same Refresh
 *  (its fetchers key on nav.refreshKey); the debt prefix invalidation
 *  covers the tree, the scope endpoints and every panel.
 *  `onInvalidate` runs inside that Refresh for a page whose SCOPE itself
 *  is fetched data (Yield Streaks: the registry decides the allowed
 *  curves) — it bumps the page's own key, since the registry fetcher
 *  must run before the nav it scopes. */
export function useDebtCurveNav(
  isCodeAllowed: (code: string) => boolean,
  codeRefusedMessage: string,
  onInvalidate?: () => void,
): SecNavState {
  return useSecNav({
    themesSources: { debt: DEBT_NAV_SOURCE },
    defaultSecType: "debt",
    dataLabel: "classification",
    isCodeAllowed,
    codeRefusedMessage,
    onInvalidateCache: () => {
      invalidateCacheForPrefix(DEBT_ANALYTICS_API_PREFIX);
      onInvalidate?.();
    },
  });
}
