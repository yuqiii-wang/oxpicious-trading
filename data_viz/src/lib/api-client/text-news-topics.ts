/**
 * Analysis Text — Trending Topics (热门话题).
 * The keyword-presence panel endpoints behind
 * /analysis/text/trending-topics. text.news_topics is built by
 * text.news_topics (the nightly analysis_daily tier); the text schema is
 * recomputed offline by the Python pipeline, so the client relies on the
 * LRU TTL cache only (no version check).
 */
import { fetchJson } from "./_cache";
import type {
  NewsTopicCalendarResponse,
  NewsTopicImplicationsResponse,
  NewsTopicKeywordsResponse,
  NewsTopicLadderResponse,
  NewsTopicsResponse,
  NewsTopicSeriesResponse,
  NewsTopicUnderlyingsResponse,
  NewsTrendingResponse,
} from "@shared/types";

const BASE = "/api/text/news-topics";

/** A topic's address — its kind plus the identity column of that kind
 *  (industry_id for kind 0, the category_code for kinds 1-2). */
export interface NewsTopicRef {
  /** 'news_topic_kind' code: 0 industry, 1 market_state, 2 theme. */
  topic_kind: number;
  industry_id?: string | null;
  category_code?: number | null;
}

function withParams(
  path: string,
  params: Record<string, string | number | null | undefined>,
): string {
  const qs = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value != null && value !== "") qs.set(key, String(value));
  }
  const s = qs.toString();
  return `${BASE}/${path}${s ? `?${s}` : ""}`;
}

/** Every topic of the panel with its vocabulary size, underlying basis
 *  and trailing-year mapping quality, plus the panel's date span. */
export function fetchNewsTopics(): Promise<NewsTopicsResponse> {
  return fetchJson<NewsTopicsResponse>(withParams("topics", {}));
}

/** One trading day's trending topics (date omitted = the ledger's
 *  latest day), each beside its underlying's live same-day move.
 *  kinds = the 'news_topic_kind' codes to list (omitted = all);
 *  minLevel = the minimum 'news_trend_level' code (omitted = elevated). */
export function fetchNewsTrending(
  date?: string | null,
  kinds?: number[],
  minLevel?: number | null,
): Promise<NewsTrendingResponse> {
  return fetchJson<NewsTrendingResponse>(withParams("trending", {
    date,
    kinds: kinds == null ? null : kinds.join(","),
    min_level: minLevel,
  }));
}

/** The trending list's day calendar — the trading days that hold topics
 *  at or above minLevel inside the kinds (omitted = all) and inside
 *  topicKeys (omitted = every topic of the kinds): the date strip's dots.
 *  The SAME scope as fetchNewsTrending, without its date. */
export function fetchNewsTopicCalendar(
  kinds?: number[] | null,
  minLevel?: number | null,
  /** The topics to count — the panel's flattened topic keys (topicKeyOf
   *  in the page's topicFormat); omitted / empty = every topic of the
   *  kinds. */
  topicKeys?: readonly string[] | null,
): Promise<NewsTopicCalendarResponse> {
  return fetchJson<NewsTopicCalendarResponse>(withParams("calendar", {
    kinds: kinds == null ? null : kinds.join(","),
    min_level: minLevel,
    topic_keys: topicKeys == null || topicKeys.length === 0
      ? null
      : topicKeys.join(","),
  }));
}

/** One topic's whole keyword vocabulary with a day's counts and every
 *  other topic each keyword also maps to. */
export function fetchNewsTopicKeywords(
  ref: NewsTopicRef,
  date?: string | null,
): Promise<NewsTopicKeywordsResponse> {
  return fetchJson<NewsTopicKeywordsResponse>(withParams("keywords", {
    ...ref,
    date,
  }));
}

/** One topic's daily series over the panel's whole span, beside the
 *  underlying's same-day / next-day return. */
export function fetchNewsTopicSeries(
  ref: NewsTopicRef,
): Promise<NewsTopicSeriesResponse> {
  return fetchJson<NewsTopicSeriesResponse>(withParams("series", { ...ref }));
}

/** The evidence ladder — what an increment of a given size meant for the
 *  underlying's move: one topic (`ref` with its identity), one kind
 *  pooled (`ref` carrying topic_kind alone), or the industry topics
 *  pooled (`ref` omitted). */
export function fetchNewsTopicLadder(
  ref?: NewsTopicRef | null,
  bigMove?: number | null,
): Promise<NewsTopicLadderResponse> {
  return fetchJson<NewsTopicLadderResponse>(withParams("ladder", {
    ...(ref ?? {}),
    big_move: bigMove,
  }));
}

/** One topic's implications read — its trending days aligned into
 *  rebased price paths (100 at the day) over −60 … +252 trading days,
 *  beside the all-days baseline, the rolling-range positions, the
 *  per-horizon forward-return stats and the underlying's own close
 *  trend. minLevel = the minimum 'news_trend_level' code (omitted =
 *  burst); the 60-day lookback is the read's fixed one. */
export function fetchNewsTopicImplications(
  ref: NewsTopicRef,
  minLevel?: number | null,
): Promise<NewsTopicImplicationsResponse> {
  return fetchJson<NewsTopicImplicationsResponse>(withParams("implications", {
    ...ref,
    min_level: minLevel,
  }));
}

/** The securities an industry topic maps to — its indices and ETFs with
 *  the day's close and return, and its stock count. */
export function fetchNewsTopicUnderlyings(
  industryId: string,
  date?: string | null,
): Promise<NewsTopicUnderlyingsResponse> {
  return fetchJson<NewsTopicUnderlyingsResponse>(withParams("underlyings", {
    industry_id: industryId,
    date,
  }));
}
