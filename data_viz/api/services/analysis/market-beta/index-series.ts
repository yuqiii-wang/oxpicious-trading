/**
 * Market Beta index series — getMarketBetaIndexSeries: the LIGHT
 * close + trading_amount daily series for a list of index codes (one flat
 * query over stats.index_basic_stats). The shared read for panels that plot
 * only close / turnover — the market-trend overview used to pull the full
 * OHLC+MA baseline bundle per index (4 requests, MA/PE mostly unused).
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import type {
  MarketBetaIndexSeries,
  MarketBetaIndexSeriesResponse,
} from "@shared/types";

interface DbIndexSeriesRow extends QueryResultRow {
  code: string;
  date: Date | string;
  close: number | null;
  trading_amount: number | null;
}

export async function getMarketBetaIndexSeries(
  rawCodes: string[],
): Promise<MarketBetaIndexSeriesResponse> {
  const codes = rawCodes
    .map((s) => (s ?? "").trim())
    .filter((s) => s.length > 0);
  if (codes.length === 0) throw new Error("Missing 'codes' parameter");

  const rows = await querySqlView<DbIndexSeriesRow>(
    "data_viz/api/services/analysis/market-beta/index-series/series",
    { codes },
  );

  const byCode = new Map<string, MarketBetaIndexSeries>();
  for (const r of rows) {
    let s = byCode.get(r.code);
    if (!s) {
      s = { code: r.code, rows: [] };
      byCode.set(r.code, s);
    }
    s.rows.push({
      date: formatDate(r.date),
      close: toNum(r.close),
      trading_amount: toNum(r.trading_amount),
    });
  }
  return { series: Array.from(byCode.values()) };
}
