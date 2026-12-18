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

/** The categories' display labels (the nav's Category row — shared by the
 *  Portfolio and Forecast pages' identical classification nav). */
export const PORTFOLIO_CATEGORY_LABELS: Record<PortfolioCategory, string> = {
  debt_treasury: "国债",
  debt_credit: "信用债",
  equity_defensive: "低波低估值",
  equity_high_vol: "高波动",
};

/** Every category in display order (the Category row's chip order). */
export const PORTFOLIO_CATEGORIES: ReadonlyArray<PortfolioCategory> = [
  "debt_treasury",
  "debt_credit",
  "equity_defensive",
  "equity_high_vol",
];

/** The categories whose members carry NO sec_type (the ChinaBond curves)
 *  — their Category-Scope row hides and they always read the whole
 *  category. */
export const DEBT_PORTFOLIO_CATEGORIES: ReadonlyArray<PortfolioCategory> = [
  "debt_treasury",
  "debt_credit",
];

/** The Category-Scope row's value type — the sec_type filter UNDER the
 *  category (its parent filter); the debt curves carry no sec_type. */
export type PortfolioCategoryScope = Exclude<PortfolioSecType, "debt">;

/** The Category-Scope row's options (All | Index | ETF | Stock). */
export const PORTFOLIO_CATEGORY_SCOPES: ReadonlyArray<PortfolioCategoryScope> = [
  "all",
  "index",
  "etf",
  "stock",
];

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
  /** The code is ticked onto the Portfolio page's watch list
   *  (strategy.watch_list) — the list's Watch column renders it. */
  watched: boolean;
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
  /** The Watch List Selected mode — only strategy.watch_list codes, ranked
   *  as their own peer group (no nav picks accompany it). */
  watchedOnly?: boolean;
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
  if (filter.watchedOnly) params.set("watched_only", "true");
  return fetchJson<PortfolioPerformanceResponse>(
    `/api/strategy/portfolio/performance?${params.toString()}`);
}

// ---------------------------------------------------------------------------
//  The watch list (strategy.watch_list) — tick / un-tick one code.
//  The read side rides fetchPortfolioPerformance (rows carry `watched`;
//  watchedOnly serves Selected) — only the two writes live here.
// ---------------------------------------------------------------------------

/** A concrete universe member — the watch list never carries the 'all'
 *  scope itself. */
export type PortfolioWatchSecType = Exclude<PortfolioSecType, "all">;

export interface PortfolioWatchToggleResponse {
  ok: boolean;
  watched: boolean;
  /** DELETE only — whether a row was actually removed. */
  removed?: boolean;
}

/** Tick a code onto the watch list (POST; re-ticking refreshes added_at). */
export async function addPortfolioWatchItem(
  secType: PortfolioWatchSecType,
  code: string,
): Promise<PortfolioWatchToggleResponse> {
  const res = await fetch("/api/strategy/portfolio/watch-list", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ sec_type: secType, code }),
  });
  if (!res.ok) {
    throw new Error(`watch-list add failed: HTTP ${res.status}`);
  }
  return (await res.json()) as PortfolioWatchToggleResponse;
}

/** Un-tick a code from the watch list (DELETE). */
export async function removePortfolioWatchItem(
  secType: PortfolioWatchSecType,
  code: string,
): Promise<PortfolioWatchToggleResponse> {
  const params = new URLSearchParams({ sec_type: secType, code });
  const res = await fetch(`/api/strategy/portfolio/watch-list?${params.toString()}`, {
    method: "DELETE",
  });
  if (!res.ok) {
    throw new Error(`watch-list remove failed: HTTP ${res.status}`);
  }
  return (await res.json()) as PortfolioWatchToggleResponse;
}
