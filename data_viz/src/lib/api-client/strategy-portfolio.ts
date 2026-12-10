/**
 * Strategy Portfolio tab — api-client for the classification nav trees
 * and the ordered performance list (GET /api/strategy/portfolio/*).
 *
 * TTL-only cache: the substrate tables refresh on every singleton run
 * (the sync hook), so a short TTL keeps the tab honest without a
 * dedicated invalidation path (RefreshButton drops it via the prefix).
 */
import { fetchJson } from "./_cache";
import type { SectorNode, StrategyNode } from "@shared/types";

export type PortfolioSecType = "all" | "index" | "etf" | "stock" | "debt";

/** The Portfolio scope's category codes (static.label_dim
 * 'portfolio_category') — null = All (the default scope). */
export type PortfolioCategory =
  | "debt_treasury" | "debt_credit"
  | "equity_defensive" | "equity_high_vol";

export const PORTFOLIO_CATEGORY_CODES: Record<PortfolioCategory, number> = {
  debt_treasury: 0,
  debt_credit: 1,
  equity_defensive: 2,
  equity_high_vol: 3,
};

export interface PortfolioNavResponse {
  mode: number;
  sec_type: PortfolioSecType;
  category: number | null;
  category_label: string | null;
  sectors: SectorNode[];
  strategies: StrategyNode[];
}

export function fetchPortfolioNav(
  secType: PortfolioSecType,
  category: PortfolioCategory | null,
  exchange?: string | null,
): Promise<PortfolioNavResponse> {
  const params = new URLSearchParams({ sec_type: secType });
  if (category !== null) params.set("category", String(PORTFOLIO_CATEGORY_CODES[category]));
  if (exchange) params.set("exchange", exchange);
  return fetchJson<PortfolioNavResponse>(
    `/api/strategy/portfolio/nav?${params.toString()}`);
}

export interface PortfolioPerformanceRow {
  rank: number;
  seq_id: number;
  sec_type: string;
  code: string;
  name: string | null;
  sector_label: string | null;
  industry_label: string | null;
  category: number;
  category_label: string;
  strategy_name: string;
  total_pnl: number | null;
  return_pct: number | null;
  risk_score: number | null;
  risk_grade: string | null;
  n_trades: number | null;
  run_start_date: string | null;
  run_end_date: string | null;
  as_of: string | null;
  /** 0.5·pct(pnl) + 0.5·(1−pct(risk)) over the filtered peer group. */
  composite: number;
}

export interface PortfolioPerformanceResponse {
  mode: number;
  sec_type: PortfolioSecType;
  category: number | null;
  category_label: string | null;
  strategy_name: string | null;
  rows: PortfolioPerformanceRow[];
}

/** The nav picks that narrow the performance list (null = All). */
export interface PortfolioPerfFilter {
  sectorId?: string | null;
  industrySlug?: string | null;
  strategySector?: string | null;
  themeSlug?: string | null;
  strategyName?: string | null;
}

export function fetchPortfolioPerformance(
  secType: PortfolioSecType,
  category: PortfolioCategory | null,
  filter: PortfolioPerfFilter = {},
): Promise<PortfolioPerformanceResponse> {
  const params = new URLSearchParams({ sec_type: secType });
  if (category !== null) params.set("category", String(PORTFOLIO_CATEGORY_CODES[category]));
  if (filter.strategyName) params.set("strategy_name", filter.strategyName);
  if (filter.sectorId) params.set("sector_id", filter.sectorId);
  if (filter.industrySlug) params.set("industry_slug", filter.industrySlug);
  if (filter.strategySector) params.set("strategy_sector", filter.strategySector);
  if (filter.themeSlug) params.set("theme_slug", filter.themeSlug);
  return fetchJson<PortfolioPerformanceResponse>(
    `/api/strategy/portfolio/performance?${params.toString()}`);
}
