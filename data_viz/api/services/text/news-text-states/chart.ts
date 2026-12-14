/**
 * News Text States — the daily news-mood panel service
 * (text.news_text_daily, built by text.news_text_daily):
 * getNewsTextStatesChart (one source class's daily mood series against its
 * index close, with the trailing same-day correlation) and
 * getNewsTextMappingStats (how well a class tracks the index, on every
 * day with a reading and on the reliably-sampled days). The former
 * source-classes side-by-side reader was removed 2026-12-12 with the chart
 * it served (user-directed).
 * The panel is a COINCIDENT reader of the index (same-day r 0.61 over all
 * classes / 0.69 social, 2023+) with no forward relation — the service
 * serves no forward-return statistic on purpose.
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView } from "@api/lib/sql-views";
import { HttpError } from "@api/lib/http";
import type { QueryResultRow } from "pg";
import { LABEL_CODE } from "@api/services/infra/label-codes.js";
import type {
  NewsTextMappingStatsResponse,
  NewsTextMappingStatsRow,
  NewsTextStatesChartResponse,
  NewsTextStatesChartRow,
} from "@shared/types";

const VIEW_ROOT = "data_viz/api/services/text/news-text-states/";

/** The panel's one produced scope ('news_scope_kind' 0) and its return
 *  index — the pipeline's MARKET_INDEX_CODE. */
const KIND_MARKET = LABEL_CODE.news_scope_kind.market_all;
const MARKET_INDEX_CODE = "000001";

/** 'news_source_class' codes: 0 all, 1 social, 2 official, 3 web. */
const SOURCE_CLASSES = new Set<number>(
  Object.values(LABEL_CODE.news_source_class),
);

/** The scored-article floor of a trustworthy daily reading (the
 *  2026-12-12 study: same-day r 0.02 on 1-3 scored articles, ~0.45 from
 *  8) — the 'reliable' basis of the mapping stats. */
export const RELIABLE_MIN_SCORED = 8;

interface DbChartRow extends QueryResultRow {
  date: Date | string;
  close: number | string | null;
  ret: number | string | null;
  n_scored: number | string | null;
  sent_level: number | string | null;
  sent_z: number | string | null;
  sent_ema3: number | string | null;
  sent_ema10: number | string | null;
  sent_delta: number | string | null;
  kw_tone_z: number | string | null;
  roll_n: number | string | null;
  roll_corr: number | string | null;
}

interface DbMappingStatsRow extends QueryResultRow {
  basis: string;
  n_days: number | string;
  same_day_r: number | string | null;
  next_day_r: number | string | null;
}

/** Parse + validate the requested source class. Default = all sources. */
export function parseSourceClass(raw: string | undefined | null): number {
  const code = raw == null || raw === "" ? 0 : Number(raw);
  if (!Number.isInteger(code) || !SOURCE_CLASSES.has(code)) {
    throw HttpError.invalidParam(
      "source_class",
      "must be one of 0 (all), 1 (social), 2 (official), 3 (web)");
  }
  return code;
}

export async function getNewsTextStatesChart(
  rawClass: string | undefined | null,
): Promise<NewsTextStatesChartResponse> {
  const code = parseSourceClass(rawClass);
  const cls = LABEL_CODE.news_source_class;
  const chartRows = await querySqlView<DbChartRow>(VIEW_ROOT + "chart_series", {
    scope_kind: KIND_MARKET,
    scope_code: MARKET_INDEX_CODE,
    source_class: code,
    // the keyword tone z is a date-level quantity living on the base row
    base_kind: KIND_MARKET,
    base_class: cls.all,
  });
  const rows: NewsTextStatesChartRow[] = chartRows.map((r) => ({
    date: formatDate(r.date),
    close: toNum(r.close),
    ret: toNum(r.ret),
    n_scored: toNum(r.n_scored),
    sent_level: toNum(r.sent_level),
    sent_z: toNum(r.sent_z),
    sent_ema3: toNum(r.sent_ema3),
    sent_ema10: toNum(r.sent_ema10),
    sent_delta: toNum(r.sent_delta),
    kw_tone_z: toNum(r.kw_tone_z),
    roll_n: toNum(r.roll_n),
    roll_corr: toNum(r.roll_corr),
  }));
  return { source_class: code, rows };
}

export async function getNewsTextMappingStats(
  rawClass: string | undefined | null,
  rawReliableMin: string | undefined | null,
): Promise<NewsTextMappingStatsResponse> {
  const code = parseSourceClass(rawClass);
  const reliableMin = rawReliableMin == null || rawReliableMin === ""
    ? RELIABLE_MIN_SCORED
    : Number(rawReliableMin);
  if (!Number.isInteger(reliableMin) || reliableMin < 1 || reliableMin > 100) {
    throw HttpError.invalidParam(
      "reliable_min", "must be an integer in 1..100");
  }
  const dbRows = await querySqlView<DbMappingStatsRow>(
    VIEW_ROOT + "mapping_stats",
    {
      scope_kind: KIND_MARKET,
      scope_code: MARKET_INDEX_CODE,
      source_class: code,
      reliable_min: reliableMin,
    },
  );
  const rows: NewsTextMappingStatsRow[] = dbRows.map((r) => ({
    basis: r.basis === "reliable" ? "reliable" : "all",
    n_days: toNum(r.n_days) ?? 0,
    same_day_r: toNum(r.same_day_r),
    next_day_r: toNum(r.next_day_r),
  }));
  return { source_class: code, reliable_min: reliableMin, rows };
}
