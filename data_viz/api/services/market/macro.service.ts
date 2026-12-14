/**
 * Macro service — queries stats.v_macro_daily with date-range filtering
 * pushed down to the database (index-driven WHERE clause).
 *
 * The view joins macro_identity + macro_basic_stats so each query returns
 * one row per (code, date) — the macro daily family by asset class:
 * precious metals (SGE Au99.99/Ag99.99 spot CNY + COMEX GC/SI main
 * continuous USD), energy (NYMEX NG nat gas / CL WTI crude) and crypto
 * (Binance-mirror BTC/ETH), loaded by builds.macro. Units ride
 * macro_identity.unit (never converted).
 */
import { query, queryRows, toDateParam, formatDate, toNum } from "../../lib/db.js";
import { renderSqlView, sqlFrag } from "../../lib/sql-views.js";
import { labelDecodeSql } from "../infra/label-codes.js";
import { buildSectorThemesFromRows, type StrategyThemeInputRow } from "../_shared.js";
import { listMacroClassificationMetaRows } from "../infra/classification-cache.js";
import type { QueryResultRow } from "pg";
import type {
  MacroDailyRow,
  MacroDailyResponse,
  SectorNode,
} from "../../../shared/types.js";

export interface MacroDailyQuery {
  start_date?: string;
  end_date?: string;
}

interface DbMacroRow extends QueryResultRow {
  date: Date | string;
  code: string;
  name: string;
  macro_type: number | null;
  type_label: string | null;
  asset_class: number | null;
  class_label: string | null;
  unit: string | null;
  source: string | null;
  open: number | null;
  high: number | null;
  low: number | null;
  close: number | null;
  change: number | null;
  change_pct: number | null;
  volume: number | null;
}

function transformRow(r: DbMacroRow): MacroDailyRow {
  return {
    date: formatDate(r.date),
    code: r.code ?? "",
    name: r.name ?? "",
    type_label: r.type_label ?? "",
    class_label: r.class_label ?? "",
    unit: r.unit ?? "",
    source: r.source ?? "",
    open: toNum(r.open),
    high: toNum(r.high),
    low: toNum(r.low),
    close: toNum(r.close),
    change: toNum(r.change),
    change_pct: toNum(r.change_pct),
    volume: toNum(r.volume),
  };
}

// Columns selected from v_macro_daily — kept in sync with transformRow.
// macro_type + asset_class decode through the label index (macro_type /
// asset_class domains) — the code columns ride along for the UI's
// per-instrument / per-group grouping.
const SELECT_COLUMNS = `
  date,
  code,
  name,
  macro_type,
  ${labelDecodeSql("macro_type", "macro_type")} AS type_label,
  asset_class,
  ${labelDecodeSql("asset_class", "asset_class")} AS class_label,
  unit,
  source,
  open, high, low, close,
  change, change_pct,
  volume
`;

export async function getMacroDaily(
  query_in: MacroDailyQuery,
): Promise<MacroDailyResponse> {
  const params: unknown[] = [];
  const where: string[] = [];
  let i = 1;

  const startDate = toDateParam(query_in.start_date);
  const endDate = toDateParam(query_in.end_date);

  if (startDate) {
    where.push(`date >= $${i++}::date`);
    params.push(startDate);
  }
  if (endDate) {
    where.push(`date <= $${i++}::date`);
    params.push(endDate);
  }

  const whereClause = where.length > 0 ? `WHERE ${where.join(" AND ")}` : "";

  // Fetch sorted rows — the SELECT lives in the sql view
  // data_viz/api/services/macro/daily (select_columns + where_clause are
  // fragment args; the date params stay positional $1/$2 inside the
  // where_clause fragment).
  const { sql } = renderSqlView("data_viz/api/services/macro/daily", {
    select_columns: sqlFrag(SELECT_COLUMNS),
    where_clause: sqlFrag(whereClause),
  });
  const rows = await queryRows<DbMacroRow>(sql, params);

  if (rows.length === 0) {
    return { dates: [], rows: [], minDate: "", maxDate: "" };
  }

  // Also fetch global min/max dates for the full table (not just filtered)
  // so the frontend can show the complete date range.
  const minMax = await query<{ min_date: Date; max_date: Date }>(
    renderSqlView("data_viz/api/services/macro/date_range").sql,
  );
  const minDate = formatDate(minMax.rows[0]?.min_date);
  const maxDate = formatDate(minMax.rows[0]?.max_date);

  const transformed = rows.map(transformRow);
  // One row per (code, date) — the date axis is the unique sorted set.
  const dates = [...new Set(transformed.map((r) => r.date))].sort();

  return { dates, rows: transformed, minDate, maxDate };
}

// ----------------------------------------------------------------------------
//  Macro themes — the classification nav's macro-mode tree off
//  stats.macro_classification (L1 macro scope US 美国宏观 / GLOBAL 全球宏观
//  / CN 中国宏观 → L2 asset class → the series as the L3 item). The build
//  denormalizes the labels and the display order (sort_order = the static
//  JSON's declaration order), so the tree is a straight
//  buildSectorThemesFromRows with preserveOrder. Macro has no strategy
//  column — the nav hides its right column (strategyThemes: async () => []
//  on the UI side). Inactive series (no observation in the trailing year)
//  never reach the tree.
// ----------------------------------------------------------------------------
export async function listMacroThemes(): Promise<SectorNode[]> {
  const rows = await listMacroClassificationMetaRows();
  const treeRows: StrategyThemeInputRow[] = rows.map((r) => ({
    code: r.code,
    name: r.name ?? "",
    sector_id: r.sector_id,
    sector_label: r.sector_label,
    industry_id: r.industry_id,
    industry_label: r.industry_label,
    industry_slug: r.industry_slug,
    is_industry_not_strategy: r.is_industry_not_strategy === true,
  }));
  return buildSectorThemesFromRows(treeRows, { preserveOrder: true });
}
