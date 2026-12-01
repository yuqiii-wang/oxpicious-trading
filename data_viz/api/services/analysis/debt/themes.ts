/**
 * Debt nav tree — listDebtThemes: the classification nav's debt-mode tree
 * of the ChinaBond YIELD CURVES (L1 risk class 利率债 / 信用债 → L2 the
 * curve family 国债 / 中短期票据 / 城投债 / 二级资本债 / 同业存单 → the
 * curve as the L3 item), read off the debt-type classification static
 * static.debt_classification. Serves the shared GET /api/analysis/debt/themes
 * route every debt-mode nav plugs in (DEBT_NAV_SOURCE on the UI side).
 *
 * A picked item's code is a curve key (`cgb`, `mtn_aaa`, …) — the
 * yield-curve readers (curves.ts) follow it to the curve's rows. Bond
 * SECURITIES (sector 债券) are not here: they are ordinary index / etf
 * items of the per-sec_type trees.
 *
 * SQL in the sql_views template under
 * database/sql_views/data_viz/api/services/analysis/debt/themes/.
 */
import { querySqlView } from "@api/lib/sql-views";
import { buildSectorThemesFromRows, type StrategyThemeInputRow } from "@api/services/_shared";
import type { QueryResultRow } from "pg";
import type { DebtBroadMarketFlagshipsResponse, SectorNode } from "@shared/types";

type DbRow = QueryResultRow & Record<string, unknown>;

const VIEW_ROOT = "data_viz/api/services/analysis/debt/themes/";

export async function listDebtThemes(): Promise<SectorNode[]> {
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}curve_tree`);
  const treeRows: StrategyThemeInputRow[] = rows.map((r) => ({
    code: String(r.code),
    name: String(r.name ?? ""),
    sector_id: String(r.sector_id),
    sector_label: String(r.sector_label ?? ""),
    industry_id: String(r.industry_id),
    industry_label: String(r.industry_label ?? ""),
    industry_slug: String(r.industry_slug ?? ""),
    is_industry_not_strategy: r.is_industry_not_strategy === true,
  }));
  return buildSectorThemesFromRows(treeRows);
}

/** The debt-EQUITY pages' nav scope — listDebtBroadMarketFlagships: the
 *  broad-market FLAGSHIP indices (the benchmark_broadmarket tag: 上证指数 /
 *  上证50 / 沪深300 / 科创50 / 深证成指 / 创业板指) with their display names. The
 *  Equity-Bond Premium and the Stock-Bond See-Saw pages gate their
 *  classification nav to this list (useSecNav's isCodeAllowed — every
 *  other index item renders disabled). Serves GET
 *  /api/analysis/debt/themes/broad-market-flagships. */
export async function listDebtBroadMarketFlagships(): Promise<DebtBroadMarketFlagshipsResponse> {
  const rows = await querySqlView<DbRow>(`${VIEW_ROOT}broad_market_flagships`);
  return {
    items: rows.map((r) => ({ code: String(r.code), name: String(r.name ?? "") })),
  };
}
