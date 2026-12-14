/**
 * Oracle page nav/codes API wiring — the themes sources and the codes
 * fetchers behind the page's SecCodesPageShell. Split out of index.tsx
 * so the page file only exports the component (the
 * Volatility/navSources.ts precedent).
 *
 * Nav trees per scope:
 *   index — the shared classification endpoints the market-crowdedness
 *     page already exposes (same FULL classification universe,
 *     stats.sec_classification type='index') — no duplicate endpoint.
 *   debt — DEBT_NAV_SOURCE (the ChinaBond yield-curve tree: the nav's
 *     pick is the curve; the tenor rides the nav's Tenor row — the
 *     shell-owned pick, 2026-12-01).
 * The CODES lists are data-scoped instead: the security fetcher serves
 * the codes that have decisions (every index code with an oracle
 * action — the pipeline's data-driven universe since the 2026-11-28
 * widening; the 10 study indices before); the debt fetcher serves the
 * CURVES that have decisions with each curve's registered tenors (the
 * debt codes view aggregates the 'cgb_10y'-shape keys).
 */
import type { SecNavSecType, SecNavThemesSource } from "@/shared/components/sec-nav";
import { DEBT_NAV_SOURCE } from "@/shared/components/sec-nav";
import {
  fetchMarketCrowdednessStrategyThemes,
  fetchMarketCrowdednessThemes,
  fetchOracleCodes,
} from "@/lib/api-client";
import type { OracleSecType } from "@/lib/api-client";
import type { SecDebtCodeEntry } from "@/analysis/pages/shared/SecCodesPageShell";

/** Nav trees endpoints for the page's scopes (index + debt). */
export const ORACLE_THEMES_SOURCES: Partial<
  Record<SecNavSecType, SecNavThemesSource>
> = {
  index: {
    themes: (exchange) => fetchMarketCrowdednessThemes("index", exchange),
    strategyThemes: (exchange) =>
      fetchMarketCrowdednessStrategyThemes("index", exchange),
  },
  debt: DEBT_NAV_SOURCE,
};

/** Codes fetcher for SecCodesPageShell — the oracle decisions' codes
 *  for the toggle's SECURITY sec_type; the shell filters client-side
 *  by the nav selection. The exchange arg is kept for the shell's
 *  FetchSecCodes contract but unused — the codes endpoint has no
 *  exchange split. */
export function fetchOraclePageCodes(
  secType: Exclude<SecNavSecType, "all">,
  exchange: string | null,
) {
  void exchange;
  return fetchOracleCodes(secType as OracleSecType);
}

/** The DEBT scope's codes fetcher — the curves that have decisions,
 *  each with its registered tenor tokens (the nav's Tenor row). */
export async function fetchOracleDebtPageCodes(): Promise<{
  codes: SecDebtCodeEntry[];
}> {
  const res = await fetchOracleCodes("debt");
  return {
    codes: res.codes.map((c) => ({
      code: c.code,
      name: c.name,
      tenors: c.tenors ?? [],
    })),
  };
}
