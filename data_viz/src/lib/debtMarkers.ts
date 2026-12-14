/**
 * PBoC operation tooltip context — a date → info-strings map for the
 * central bank's open-market operations (outright repo, MLF, overnight
 * reverse repo), read off the debt family's daily payload.
 *
 * Shown in the chart tooltip on hover instead of dense vertical markLines:
 * the debt base option's `markerMap` slot (dataviz/features/debt/
 * base-option) prints the strings under the date header. Shared by the two
 * pages that read that payload — the Macro page's CN region (the PBoC-side
 * panels: the operations ARE the region) and the Debt page (the market-side
 * panels
 * keep the operation dates as tooltip CONTEXT — a SHIBOR spike next to a
 * same-day MLF tender reads differently). Build it from the FULL, unwindowed
 * rows so hover shows operations outside the visible window too.
 */
import type { DebtDailyRow } from "@shared/types";

// The debt quantities are stored in yuan (元) since the 2026-12-09 unit
// consolidation — markers show 亿 (÷1e8), the trader's reading unit.
const YI = 1e8;

export function buildMarkerMap(rows: DebtDailyRow[]): Map<string, string[]> {
  const map = new Map<string, string[]>();
  for (const r of rows) {
    if (r.outright_repo_marker === 1) {
      const info = `Outright repo: ${r.outright_repo_quantity != null ? r.outright_repo_quantity / YI : "?"}亿 (${r.outright_repo_tenor_label || "?"})`;
      const arr = map.get(r.date) ?? [];
      arr.push(info);
      map.set(r.date, arr);
    }
    if (r.mlf_marker === 1) {
      const info = `MLF: ${r.mlf_quantity != null ? r.mlf_quantity / YI : "?"}亿 (${r.mlf_tenor_label || "?"})`;
      const arr = map.get(r.date) ?? [];
      arr.push(info);
      map.set(r.date, arr);
    }
    if (r.omo_quantity_1d != null && r.omo_quantity_1d > 0) {
      const info = `Overnight rev-repo: ${r.omo_quantity_1d / YI}亿 (1D)`;
      const arr = map.get(r.date) ?? [];
      arr.push(info);
      map.set(r.date, arr);
    }
  }
  return map;
}
