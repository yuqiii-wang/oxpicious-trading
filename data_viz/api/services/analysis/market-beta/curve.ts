/**
 * Market Beta industry curve — getIndustryCurve: ONE industry's composite
 * close series, nothing else.
 *
 * The light counterpart of getMarketBetaChart (chart.ts): that endpoint
 * returns every member index's close series plus the benchmark series and
 * the 4-slice aggregation, which a page renders as one line per member
 * index. A page that only needs the industry's OWN curve — the News page's
 * trend card, where the curve is context for the news dots — reads this
 * instead: one series over the same dates, a fraction of the payload.
 *
 * The curve is stats.industry_basic_stats's 'all' pool slice: mean_close,
 * the member indices' mean close rebased to 100 at history start (the
 * composite the repo dates industry moves by — today_industry_change,
 * is_big_fluctuation). The industry label rides along for the card header.
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView } from "@api/lib/sql-views";
import type { QueryResultRow } from "pg";
import type {
  IndustryCurveResponse,
  IndustryCurveRow,
} from "@shared/types";

interface DbIndustryCurveRow extends QueryResultRow {
  date: Date | string;
  mean_close: number | null;
  index_count: number | null;
}

/**
 * Fetch + shape ONE industry's composite curve. Rows are date-ascending;
 * an industry without composite rows (never built by builds.industry)
 * yields an empty `rows` — the caller renders its empty state.
 */
export async function getIndustryCurve(
  rawIndustryId: string,
): Promise<IndustryCurveResponse> {
  const industryId = (rawIndustryId ?? "").trim();
  if (!industryId) throw new Error("Missing 'industry_id' parameter");

  // The curve's SELECT lives in the sql view
  // data_viz/api/services/analysis/market-beta/curve/industry_curve; the
  // label reuses the chart service's industry_label view.
  const [curveRows, labelRows] = await Promise.all([
    querySqlView<DbIndustryCurveRow>(
      "data_viz/api/services/analysis/market-beta/curve/industry_curve",
      { industry_id: industryId },
    ),
    querySqlView<{ industry_label: string | null }>(
      "data_viz/api/services/analysis/market-beta/chart/industry_label",
      { industry_id: industryId },
    ),
  ]);

  const rows: IndustryCurveRow[] = curveRows.map((r) => ({
    date: formatDate(r.date),
    mean_close: toNum(r.mean_close),
    index_count: r.index_count == null ? null : Number(r.index_count),
  }));

  return {
    industry_id: industryId,
    industry_label: labelRows[0]?.industry_label ?? "",
    rows,
  };
}
