/**
 * Portfolio tab services — the classification nav trees + the ordered
 * performance list of the Portfolio strategy surface
 * (strategy.portfolio_classification / strategy.portfolio_performance,
 * written by strategy.portfolio on every singleton run).
 *
 * The Portfolio scope has NO sec_type axis of its own (user-directed
 * 2026-12-10: Portfolio IS the scope; the cascade beneath it is category
 * → category-scope → sector/strategy → industry): sec_type 'all' spans
 * the whole classified universe, and the page's Category-Scope row passes
 * 'index' | 'etf' | 'stock' as the sec_type filter UNDER the picked
 * category (debt categories never pass one — their curves carry no
 * sec_type). The debt curves join the tree through the category-driven
 * branch (国债 / 信用债) the service appends for the debt-bearing
 * categories.
 *
 *   fetchPortfolioNav          → GET /api/strategy/portfolio/nav
 *   fetchPortfolioPerformance  → GET /api/strategy/portfolio/performance
 */
import { querySqlView, type SqlViewValue } from "@api/lib/sql-views";
import { matchesExchange } from "@api/lib/classify-etf";
import { queryRows } from "../infra/db.service.js";
import { loadSqlWrite } from "../infra/sql-writes.service.js";
import { HttpError } from "@api/lib/http";
import {
  buildSectorThemesFromRows,
  buildStrategyThemesFromRows,
  type StrategyThemeInputRow,
} from "@api/services/_shared";
import { parseDebtCode } from "./important-stocks.js";
import type { SectorNode, StrategyNode } from "../../../shared/types.js";
import { LABEL_CODE, LABEL_DECODE } from "../infra/label-codes.js";

/** The portfolio_mode label codes (static.label_dim mirror). */
const PORTFOLIO_MODE = LABEL_CODE.portfolio_mode;

export type PortfolioSecType = "all" | "index" | "etf" | "stock" | "debt";

export interface PortfolioNavResponse {
  mode: number;
  sec_type: PortfolioSecType;
  /** The active category code, null = All. */
  category: number | null;
  /** Decoded category label (国债 / 信用债 / 低波低估值 / 高波动), null = All. */
  category_label: string | null;
  sectors: SectorNode[];
  strategies: StrategyNode[];
}

interface NavClassRow {
  sec_type: string;
  code: string;
  name: string | null;
  sector_id: string;
  sector_label: string;
  industry_id: string;
  industry_label: string;
  industry_slug: string;
  is_industry_not_strategy: boolean;
  exchange: string | null;
}

interface DebtCurveRow {
  code: string;
  name: string;
  sector_id: string;
  industry_id: string;
}

// The debt branch's L1 sectors — the portfolio_category debt split's own
// display labels (a curve's static.debt_classification sector_id decides
// membership).
const DEBT_SECTOR_LABELS: Record<string, string> = {
  RATES: "国债",
  CREDIT: "信用债",
};

/** The categories whose members include ChinaBond debt curves. */
const DEBT_CATEGORIES: ReadonlyArray<number | null> = [null, 0, 1];

function categoryOrNull(raw: unknown): number | null {
  if (raw === undefined || raw === null || raw === "" || raw === "all") return null;
  const n = Number(raw);
  return Number.isFinite(n) ? n : null;
}

function toTreeRow(r: NavClassRow, isIndustry: boolean): StrategyThemeInputRow {
  return {
    code: r.code, name: r.name ?? "",
    sector_id: r.sector_id, sector_label: r.sector_label,
    industry_id: r.industry_id, industry_label: r.industry_label,
    industry_slug: r.industry_slug, is_industry_not_strategy: isIndustry,
  };
}

export async function fetchPortfolioNav(
  rawSecType: string | undefined | null,
  rawCategory: unknown,
  rawExchange?: string | null,
  modeLabel: string = "singleton",
): Promise<PortfolioNavResponse> {
  const secType = ((rawSecType ?? "all").trim().toLowerCase() as PortfolioSecType);
  const category = categoryOrNull(rawCategory);
  const mode = PORTFOLIO_MODE[modeLabel] ?? 0;
  const exFilter = (rawExchange ?? "").trim() || null;
  const categoryLabel = category === null ? null
    : (LABEL_DECODE.portfolio_category[category] ?? null);

  // Equity members: the classified codes under their sec_classification
  // rows (both dimensions). Debt members: the ChinaBond curves — the
  // branch appears whenever the category can carry debt.
  const wantsDebt = DEBT_CATEGORIES.includes(category);
  const wantsEquity = category === null || category >= 2;

  const [classRows, debtRows] = await Promise.all([
    wantsEquity
      ? querySqlView<NavClassRow>("strategy/portfolio/nav_rows", {
          mode,
          sec_type: secType as SqlViewValue,
          category: category as SqlViewValue,
        })
      : Promise.resolve([] as NavClassRow[]),
    wantsDebt
      ? querySqlView<DebtCurveRow>("strategy/portfolio/debt_curves", {
          category: category as SqlViewValue,
        })
      : Promise.resolve([] as DebtCurveRow[]),
  ]);

  const filtered = exFilter
    ? classRows.filter((r) => matchesExchange(r.exchange, exFilter))
    : classRows;
  const sectorRows: StrategyThemeInputRow[] = filtered
    .filter((r) => r.is_industry_not_strategy)
    .map((r) => toTreeRow(r, true));
  const strategyRows: StrategyThemeInputRow[] = filtered
    .filter((r) => !r.is_industry_not_strategy)
    .map((r) => toTreeRow(r, false));
  // The debt branch appends as its own L1 sectors (国债 / 信用债) so an
  // All-category tree carries both the equity sectors and the curve
  // families in one cascade.
  const debtTreeRows: StrategyThemeInputRow[] = debtRows.map((r) => ({
    code: r.code,
    name: r.name,
    sector_id: r.sector_id,
    sector_label: DEBT_SECTOR_LABELS[r.sector_id] ?? r.sector_id,
    industry_id: r.industry_id,
    industry_label: r.name,
    industry_slug: r.industry_id.toLowerCase(),
    is_industry_not_strategy: true,
  }));

  return {
    mode,
    sec_type: secType,
    category,
    category_label: categoryLabel,
    sectors: buildSectorThemesFromRows([...debtTreeRows, ...sectorRows]),
    strategies: buildStrategyThemesFromRows(strategyRows),
  };
}

// ---------------------------------------------------------------------------

export interface PortfolioPerformanceRow {
  rank: number;
  seq_id: number;
  sec_type: string;
  code: string;
  /** Display name (equity identity / debt curve name + tenor). */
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

interface PerfDbRow {
  rank: string | number;
  seq_id: number;
  sec_type: string;
  code: string;
  strategy_name: string;
  category: number;
  total_pnl: string | null;
  return_pct: string | null;
  risk_score: string | null;
  risk_grade: string | null;
  n_trades: number | null;
  run_start_date: string | Date | null;
  run_end_date: string | Date | null;
  as_of: string | Date | null;
  composite: string;
  watched: boolean;
  name: string | null;
  sector_label: string | null;
  industry_label: string | null;
}

function toNum(v: string | number | null): number | null {
  if (v === null || v === undefined) return null;
  const n = typeof v === "number" ? v : Number(v);
  return Number.isFinite(n) ? n : null;
}

function fmtDate(v: string | Date | null): string | null {
  if (v === null || v === undefined) return null;
  const d = v instanceof Date ? v : new Date(v);
  return Number.isNaN(d.getTime()) ? String(v) : d.toISOString().slice(0, 10);
}

export interface PortfolioPerfQuery {
  sec_type: PortfolioSecType;
  category: number | null;
  strategy_name: string | null;
  sector_id: string | null;
  industry_slug: string | null;
  strategy_sector: string | null;
  theme_slug: string | null;
  /** true = the Watch List Selected mode: only strategy.watch_list codes,
   *  ranked as their own peer group. */
  watched_only?: boolean | null;
}

export async function fetchPortfolioPerformance(
  query: PortfolioPerfQuery,
  modeLabel: string = "singleton",
): Promise<PortfolioPerformanceResponse> {
  const secType = query.sec_type;
  const category = query.category;
  const mode = PORTFOLIO_MODE[modeLabel] ?? 0;
  const categoryLabel = category === null ? null
    : (LABEL_DECODE.portfolio_category[category] ?? null);

  const rows = await querySqlView<PerfDbRow>("strategy/portfolio/performance", {
    mode,
    sec_type: secType as SqlViewValue,
    category: category as SqlViewValue,
    strategy_name: query.strategy_name as SqlViewValue,
    sector_id: query.sector_id as SqlViewValue,
    industry_slug: query.industry_slug as SqlViewValue,
    strategy_sector: query.strategy_sector as SqlViewValue,
    theme_slug: query.theme_slug as SqlViewValue,
    watched_only: (query.watched_only ?? null) as SqlViewValue,
  });
  return {
    mode,
    sec_type: secType,
    category,
    category_label: categoryLabel,
    strategy_name: query.strategy_name,
    rows: rows.map((r) => {
      const name = r.name ?? "";
      // A debt code is <curve>_<tenor> — append the tenor so the list
      // distinguishes the curve's rows (the identity name is the curve's).
      const debt = parseDebtCode(r.code);
      return {
        rank: Number(r.rank),
        seq_id: r.seq_id,
        sec_type: r.sec_type,
        code: r.code,
        name: debt ? `${name} · ${debt.tenor}` : name,
        sector_label: r.sector_label,
        industry_label: r.industry_label,
        category: r.category,
        category_label: LABEL_DECODE.portfolio_category[r.category] ?? String(r.category),
        strategy_name: r.strategy_name,
        total_pnl: toNum(r.total_pnl),
        return_pct: toNum(r.return_pct),
        risk_score: toNum(r.risk_score),
        risk_grade: r.risk_grade,
        n_trades: r.n_trades,
        run_start_date: fmtDate(r.run_start_date),
        run_end_date: fmtDate(r.run_end_date),
        as_of: fmtDate(r.as_of),
        composite: toNum(r.composite) ?? 0,
        watched: r.watched,
      };
    }),
  };
}

// ---------------------------------------------------------------------------

/** The sec_types a watch-list row may carry — a concrete universe only
 *  ('all' is the Portfolio scope itself, never a row). */
const WATCH_LIST_SEC_TYPES: readonly string[] = ["index", "etf", "stock", "debt"];

/** Validate one watch-list (sec_type, code) pair — the routes call this
 *  before the write; throws the route's HttpError vocabulary. */
export function requireValidWatchCode(secType: string, code: string): void {
  if (!WATCH_LIST_SEC_TYPES.includes(secType)) {
    throw new HttpError(
      400,
      "INVALID_PARAM",
      `Invalid watch-list sec_type: ${secType}. Expected one of ${WATCH_LIST_SEC_TYPES.join(", ")}.`,
    );
  }
  const trimmed = code.trim();
  if (!trimmed || trimmed.length > 32) {
    throw new HttpError(400, "INVALID_PARAM", `Invalid watch-list code: '${code}'.`);
  }
}

/** Tick a code onto the watch list (strategy.watch_list upsert —
 *  re-ticking refreshes added_at). Executed from
 *  database/sql_writes/data_viz/api/portfolio_watch_list/insert.sql. */
export async function addPortfolioWatchItem(
  secType: string,
  code: string,
): Promise<void> {
  await queryRows(
    loadSqlWrite("data_viz", "api", "portfolio_watch_list", "insert"),
    [secType, code.trim()],
  );
}

/** Un-tick a code (row delete). Returns whether a row was removed. */
export async function removePortfolioWatchItem(
  secType: string,
  code: string,
): Promise<boolean> {
  const rows = await queryRows<{ code: string }>(
    loadSqlWrite("data_viz", "api", "portfolio_watch_list", "delete"),
    [secType, code.trim()],
  );
  return rows.length > 0;
}
