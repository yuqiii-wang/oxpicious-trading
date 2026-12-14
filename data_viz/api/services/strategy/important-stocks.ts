/**
 * Strategy scope metadata readers:
 *   - Curated important stocks (stats.sec_importance_ranks, sec_type=2,
 *     importance_rank <= 1): mega-heavyweights + 沪深300 / 科创50 constituents.
 *     Backs GET /api/strategy/important-stocks and server-side run/train guards.
 *   - Standard ChinaBond debt curve × tenor registry: backs
 *     GET /api/strategy/debt-tenors and debt code parsing.
 */
import { querySqlView } from "@api/lib/sql-views";
import { LABEL_CODE } from "../infra/label-codes.js";

function normStockCode(code: string): string {
  return code.trim().toUpperCase().replace(/\.(SS|SZ|SH|BJ|HK)$/i, "");
}

export async function fetchImportantStockCodes(): Promise<string[]> {
  const rows = await querySqlView<{ code: string }>(
    "strategy/important_stocks",
    {},
  );
  return rows.map((r) => r.code);
}

export async function isImportantStock(code: string): Promise<boolean> {
  const codes = await fetchImportantStockCodes();
  const target = normStockCode(code);
  return codes.some((c) => normStockCode(c) === target);
}

export interface ParsedDebtCode {
  curve: string;
  tenor: string;
  tenorCode: number;
}

export function parseDebtCode(code: string): ParsedDebtCode | null {
  const trimmed = code.trim();
  const sep = trimmed.lastIndexOf("_");
  if (sep <= 0 || sep >= trimmed.length - 1) return null;
  const curve = trimmed.slice(0, sep);
  const tenor = trimmed.slice(sep + 1);
  const tenorCode = LABEL_CODE.bond_tenor[tenor];
  if (tenorCode === undefined) return null;
  return { curve, tenor, tenorCode };
}

export async function fetchDebtTenorsRegistry(): Promise<
  Record<string, string[]>
> {
  const rows = await querySqlView<{ curve: string; tenor: string }>(
    "strategy/debt/tenors_registry",
    {},
  );
  const out: Record<string, string[]> = {};
  for (const r of rows) {
    (out[r.curve] ??= []).push(r.tenor);
  }
  return out;
}
