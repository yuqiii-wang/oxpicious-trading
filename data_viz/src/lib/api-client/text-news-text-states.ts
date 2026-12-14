/**
 * Analysis Text — News Text States (新闻文本状态).
 * The chart / mapping-stats endpoints behind
 * /analysis/text/news-text-states. text.news_text_daily is built
 * by text.news_text_daily (the nightly analysis_daily tier); the
 * text schema is recomputed offline by the Python pipeline, so the
 * client relies on the LRU TTL cache only (no version check).
 */
import { fetchJson } from "./_cache";
import type {
  NewsTextMappingStatsResponse,
  NewsTextStatesChartResponse,
} from "@shared/types";

const BASE = "/api/text/news-text-states";

/** One source class's daily mood series + the index close / return and
 *  the trailing same-day correlation. sourceClass = the
 *  'news_source_class' code (0 all / 1 social / 2 official / 3 web);
 *  omitted = all. */
export function fetchNewsTextStatesChart(
  sourceClass?: number,
): Promise<NewsTextStatesChartResponse> {
  const params = new URLSearchParams();
  if (sourceClass != null) params.set("source_class", String(sourceClass));
  const qs = params.toString();
  return fetchJson<NewsTextStatesChartResponse>(
    `${BASE}/chart${qs ? `?${qs}` : ""}`,
  );
}

/** How well one source class's mood tracks the index: its correlation
 *  with the same-day and the next day's return, on every day with a
 *  reading and on the days with >= reliableMin scored articles. */
export function fetchNewsTextMappingStats(
  sourceClass?: number,
  reliableMin?: number,
): Promise<NewsTextMappingStatsResponse> {
  const params = new URLSearchParams();
  if (sourceClass != null) params.set("source_class", String(sourceClass));
  if (reliableMin != null) params.set("reliable_min", String(reliableMin));
  const qs = params.toString();
  return fetchJson<NewsTextMappingStatsResponse>(
    `${BASE}/mapping-stats${qs ? `?${qs}` : ""}`,
  );
}
