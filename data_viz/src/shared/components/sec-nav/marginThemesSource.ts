/**
 * marginThemesSource — shared SecNavThemesSource for the `margin` scope.
 *
 * Margin Trends covers four attributions over RONGZI (融资) cash-borrow data:
 *   • exchange — official SSE / SZSE market-wide totals (exchange-only tree,
 *                no Sector/Strategy columns)
 *   • industry — industry-level SUM/norm curves (Sector/Strategy trees,
 *                L2 industry is the leaf; items hold industry entity for search)
 *   • index    — constituent-weighted index margin (Sector/Strategy trees +
 *                L3 Index chips)
 *   • etf      — ETF liquidity-margin series (Sector/Strategy trees + L3 ETF chips)
 */
import type { MarginAttributionType } from "@shared/types";
import {
  fetchMarginTrendStrategyThemes,
  fetchMarginTrendThemes,
  invalidateCacheForPrefix,
} from "@/lib/api-client";
import type { SecNavThemesSource } from "./types";

export function createMarginThemesSource(
  attribution: MarginAttributionType,
): SecNavThemesSource {
  return {
    themes: async () =>
      attribution === "exchange" ? [] : fetchMarginTrendThemes(attribution),
    strategyThemes: async () =>
      attribution === "exchange" ? [] : fetchMarginTrendStrategyThemes(attribution),
    invalidate: () => invalidateCacheForPrefix("/api/analysis/margin-trends/"),
  };
}
