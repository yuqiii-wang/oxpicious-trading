/**
 * Benchmark price chart + industry attribution price series.
 * Extracted from the former analysis.service.ts.
 */
import { formatDate, toNum } from "../../lib/db.js";
import { querySqlView } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import type {
  BenchmarkPriceChartResponse,
  IndustryAttributionPriceSeriesResponse,
} from "../../../shared/types.js";

// ----------------------------------------------------------------------------
//  getBenchmarkPriceChart — returns the daily close series + fractional daily
//  return for ONE benchmark index. Drives the 1st plot in "Benchmark
//  Attribution" mode: the user clicks a date on this chart to set the as-of
//  date for the per-industry attribution bar charts below.
//
//  Source: stats.index_basic_stats (close). daily_return is computed via a
//  LATERAL self-join (prev-day close) — same pattern used by
//  getPerfAttrAttribution and getIndustryBenchmarkAttribution.
// ----------------------------------------------------------------------------
interface DbBenchmarkPriceRow extends QueryResultRow {
  date: Date | string;
  close: number | null;
  daily_return: number | null;
  trading_amount: number | null;
}

export async function getBenchmarkPriceChart(
  rawCode: string,
): Promise<BenchmarkPriceChartResponse> {
  const code = (rawCode ?? "").trim();
  if (!code) throw new Error("Missing 'code' parameter");

  const [priceRows, nameRows] = await Promise.all([
    querySqlView<DbBenchmarkPriceRow>(
      "data_viz/api/services/analysis/benchmark-price-chart/benchmark_price_series",
      { code },
    ),
    querySqlView<{ name: string | null }>(
      "data_viz/api/services/analysis/benchmark-price-chart/benchmark_name",
      { code },
    ),
  ]);

  return {
    code,
    name: nameRows[0]?.name ?? "",
    rows: priceRows.map((r) => ({
      date: formatDate(r.date),
      close: toNum(r.close),
      daily_return: toNum(r.daily_return),
      trading_amount: toNum(r.trading_amount),
    })),
  };
}

// ----------------------------------------------------------------------------
//  getIndustryAttributionPriceSeries — returns the non-this-industry price
//  column (the fixed 60d rolling window) + shared weight for ONE
//  (industry_id, benchmark_code) pair. Drives the green/red shade overlay +
//  the trading-amount bar highlight on the BenchmarkPriceChart; the
//  benchmark line itself comes from getBenchmarkPriceChart (fetched once per
//  benchmark, not per industry — the duplicated benchmark_close /
//  benchmark_rolling columns, the never-read daily-snapshot column and the
//  5 never-read rolling windows were trimmed 2026-12-12).
//
//  Source: analysis.industry_attributions, attribution_type='trading_amt'
//  pinned (the 'equal' rows duplicate the same daily values — without the
//  filter every date came back twice).
//
//  Only broad-market benchmarks have non-NULL non_this_industry_* values
//  (computed by the attributions step); for non-broad benchmarks the shade
//  columns are NULL and the chart skips the overlay.
// ----------------------------------------------------------------------------
interface DbAttributionPriceRow extends QueryResultRow {
  date: Date | string;
  non_this_industry_rolling_60days_price: number | null;
  benchmark_shared_weight: number | null;
  industry_label: string | null;
  benchmark_name: string | null;
  is_broad_market: boolean | null;
}

export async function getIndustryAttributionPriceSeries(
  rawIndustryId: string,
  rawBenchmarkCode: string,
): Promise<IndustryAttributionPriceSeriesResponse> {
  const industryId = (rawIndustryId ?? "").trim();
  const benchmarkCode = (rawBenchmarkCode ?? "").trim();
  if (!industryId) throw new Error("Missing 'industry_id' parameter");
  if (!benchmarkCode) throw new Error("Missing 'benchmark_code' parameter");

  // Uses LATERAL ... LIMIT 1 for industry_label to avoid row multiplication
  // when an industry has multiple member indices in stats.sec_classification.
  // The SELECT lives in the sql view
  // data_viz/api/services/analysis/benchmark-price-chart/attribution_price_series.
  const rows = await querySqlView<DbAttributionPriceRow>(
    "data_viz/api/services/analysis/benchmark-price-chart/attribution_price_series",
    { industry_id: industryId, benchmark_code: benchmarkCode },
  );

  return {
    industry_id: industryId,
    industry_label: rows[0]?.industry_label ?? industryId,
    benchmark_code: benchmarkCode,
    benchmark_name: rows[0]?.benchmark_name ?? benchmarkCode,
    is_broad_market: rows[0]?.is_broad_market ?? null,
    rows: rows.map((r) => ({
      date: formatDate(r.date),
      non_this_industry_rolling_60days_price: toNum(r.non_this_industry_rolling_60days_price),
      benchmark_shared_weight: toNum(r.benchmark_shared_weight),
    })),
  };
}
