/**
 * Market Beta beta series — getMarketBetaBeta: the rolling OLS market beta
 * (+ rolling correlation) for the selected industries vs ONE broad-market
 * benchmark, computed at READ time from the daily closes the page already
 * plots (stats.industry_basic_stats mean_close of one pool slice vs
 * stats.index_basic_stats close) — no pipeline table. The canonical
 * market-model regression r_i = α + β·r_m + ε: β over trailing
 * 60/120/252-trading-day windows, α / R² / capture ratios derived
 * client-side from the same returned series.
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import type {
  MarketBetaBetaRow,
  MarketBetaBetaSeries,
  MarketBetaBetaResponse,
} from "@shared/types";

interface DbBetaRow extends QueryResultRow {
  industry_id: string;
  date: Date | string;
  industry_close: number | null;
  benchmark_close: number | null;
  beta_60: number | null;
  beta_120: number | null;
  beta_252: number | null;
  corr_60: number | null;
  corr_120: number | null;
  corr_252: number | null;
}

export async function getMarketBetaBeta(
  rawBenchmarkCode: string,
  rawIndustryIds: string[],
  rawPoolSize: string,
): Promise<MarketBetaBetaResponse> {
  const benchmarkCode = (rawBenchmarkCode ?? "").trim();
  if (!benchmarkCode) throw new Error("Missing 'benchmark_code' parameter");
  const industryIds = rawIndustryIds
    .map((s) => (s ?? "").trim())
    .filter((s) => s.length > 0);
  if (industryIds.length === 0) {
    throw new Error("Missing 'industry_ids' parameter");
  }
  // Pool-size label code (static.label_dim 'pool_size'): 0 small / 1 mid /
  // 2 large / 3 all. Anything else than the four codes falls back to 'all'.
  const poolCode = ["0", "1", "2", "3"].includes(rawPoolSize?.trim())
    ? Number(rawPoolSize.trim())
    : 3;

  const rows = await querySqlView<DbBetaRow>(
    "data_viz/api/services/analysis/market-beta/beta/beta_series",
    {
      benchmark_code: benchmarkCode,
      industry_ids: industryIds,
      pool_size: poolCode,
    },
  );

  const byIndustry = new Map<string, MarketBetaBetaSeries>();
  for (const r of rows) {
    let s = byIndustry.get(r.industry_id);
    if (!s) {
      s = { industry_id: r.industry_id, benchmark_code: benchmarkCode, rows: [] };
      byIndustry.set(r.industry_id, s);
    }
    const row: MarketBetaBetaRow = {
      date: formatDate(r.date),
      industry_close: toNum(r.industry_close),
      benchmark_close: toNum(r.benchmark_close),
      beta_60: toNum(r.beta_60),
      beta_120: toNum(r.beta_120),
      beta_252: toNum(r.beta_252),
      corr_60: toNum(r.corr_60),
      corr_120: toNum(r.corr_120),
      corr_252: toNum(r.corr_252),
    };
    s.rows.push(row);
  }
  return {
    benchmark_code: benchmarkCode,
    pool_size: String(poolCode),
    series: Array.from(byIndustry.values()),
  };
}
