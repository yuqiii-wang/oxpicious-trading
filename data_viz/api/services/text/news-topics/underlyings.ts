/**
 * Trending Topics — the securities an INDUSTRY topic maps to
 * (stats.sec_classification): the explicit topic -> security mapping the
 * page lists under a topic — its indices and ETFs with the day's close and
 * return, and the count of its stocks.
 */
import type { Request } from "express";
import type { QueryResultRow } from "pg";
import { toNum } from "@api/lib/db";
import { HttpError } from "@api/lib/http";
import { querySqlView } from "@api/lib/sql-views";
import type {
  NewsTopicUnderlying,
  NewsTopicUnderlyingsResponse,
} from "@shared/types";
import { parseDateParam } from "./underlying.js";

const VIEW_ROOT = "data_viz/api/services/text/news-topics/underlyings/";

interface DbIndustryRow extends QueryResultRow {
  industry_id: string;
  label: string | null;
  sector_label: string | null;
  is_industry: boolean | null;
  n_indices: number | string | null;
  n_etfs: number | string | null;
  n_stocks: number | string | null;
}

interface DbSecurityRow extends QueryResultRow {
  code: string;
  name: string;
  type: string;
  aum: number | string | null;
  close: number | string | null;
  ret: number | string | null;
}

/** GET /api/text/news-topics/underlyings?industry_id=&date= — the
 *  industry's indices and ETFs on the trading day (default: latest). */
export async function getNewsTopicUnderlyings(
  req: Request,
): Promise<NewsTopicUnderlyingsResponse> {
  const industryId =
    typeof req.query.industry_id === "string" ? req.query.industry_id : "";
  if (industryId === "") {
    throw HttpError.invalidParam(
      "industry_id", "required — the industry topic's industry_id");
  }
  const date = parseDateParam(
    typeof req.query.date === "string" ? req.query.date : undefined,
    "date",
  );
  const [industryRows, securityRows] = await Promise.all([
    querySqlView<DbIndustryRow>(VIEW_ROOT + "industry", {
      industry_id: industryId,
    }),
    querySqlView<DbSecurityRow>(VIEW_ROOT + "securities", {
      industry_id: industryId,
      date,
    }),
  ]);
  const ind = industryRows[0];
  const rows: NewsTopicUnderlying[] = securityRows.map((r) => ({
    code: r.code,
    name: r.name,
    type: r.type === "index" ? "index" : "etf",
    aum: toNum(r.aum),
    close: toNum(r.close),
    ret: toNum(r.ret),
  }));
  return {
    industry_id: ind?.industry_id ?? industryId,
    label: ind?.label ?? null,
    sector_label: ind?.sector_label ?? null,
    is_industry: ind?.is_industry ?? null,
    n_indices: ind ? toNum(ind.n_indices) : null,
    n_etfs: ind ? toNum(ind.n_etfs) : null,
    n_stocks: ind ? toNum(ind.n_stocks) : null,
    date,
    rows,
  };
}
