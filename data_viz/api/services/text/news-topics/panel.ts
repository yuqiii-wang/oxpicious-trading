/**
 * Trending Topics — the keyword-presence panel readers (text.news_topics,
 * built by text.news_topics): the topic registry with the panel's day
 * roster, one trading day's trending topics, the trending list's DAY
 * CALENDAR (the date strip's dots), and one topic's keyword mapping. Each
 * day-scoped view opens with the shared underlying block
 * (./underlying.ts — newsTopicCtes), so a topic's increment always arrives
 * beside its underlying's LIVE same-day move.
 *
 * The panel is a SAME-DAY reader (verified on the built table
 * 2026-12-13): the increment tracks the underlying's move SIZE (industry
 * topics: mean absolute move 1.16% below z 1 -> 2.43% at z >= 3, r 0.125),
 * barely its sign, and has no relation to the next day's — the service
 * serves next-day returns for display only, never a forward statistic.
 */
import type { Request } from "express";
import type { QueryResultRow } from "pg";
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { decodeLabel } from "@api/services/infra/label-codes.js";
import type {
  NewsTopic,
  NewsTopicBasis,
  NewsTopicCalendarDay,
  NewsTopicCalendarResponse,
  NewsTopicDay,
  NewsTopicKeywordMapsTo,
  NewsTopicKeywordRow,
  NewsTopicKeywordsResponse,
  NewsTopicsResponse,
  NewsTrendingResponse,
  NewsTrendingRow,
} from "@shared/types";
import {
  MARKET_INDEX_CODE,
  NEWS_TOPIC_KIND,
  SCOPE_DAYS,
  newsTopicCtes,
  parseDateParam,
  parseKeyList,
  parseKindList,
  parseMinLevel,
  parseTopicRef,
} from "./underlying.js";
import type { TopicRef } from "./underlying.js";

const VIEW_ROOT = "data_viz/api/services/text/news-topics/panel/";

/** The shared block as the day-scoped readers open with (the trailing
 *  year of bars plus the viewed date — see newsTopicCtes). */
const SCOPED_CTES = () => sqlFrag(newsTopicCtes({ dateScope: true }));

const BASES: ReadonlySet<string> = new Set<NewsTopicBasis>([
  "composite", "mapped_index", "mapped_etf", "market",
]);

/** The underlying basis as a typed value (NULL for anything else). */
function toBasis(raw: string | null): NewsTopicBasis | null {
  return raw != null && BASES.has(raw) ? (raw as NewsTopicBasis) : null;
}

/** A bare industry_id made readable — the fallback name of the keyword
 *  categories that sit OUTSIDE the security classification (PORT,
 *  POWER_EQUIP, STRAT_MICRO: no classification row, so no Chinese name,
 *  no composite and no mapped security). The id is all the data holds;
 *  only its spelling is softened. */
function humanizeId(id: string): string {
  const words = id.toLowerCase().replace(/_+/g, " ").trim();
  return words === "" ? id : words[0].toUpperCase() + words.slice(1);
}

/** A topic's display label: the industry's name, else the kw_market /
 *  kw_theme label decoded from the label-code mirror (static.label_dim's
 *  TypeScript mirror), else its code. */
export function topicLabel(
  topicKind: number,
  industryLabel: string | null,
  categoryCode: number | null,
  industryId?: string | null,
): string {
  if (topicKind === NEWS_TOPIC_KIND.industry) {
    if (industryLabel != null && industryLabel !== "") return industryLabel;
    // never an empty topic name: the unclassified categories read their id
    return industryId == null ? "" : humanizeId(industryId);
  }
  const domain = topicKind === NEWS_TOPIC_KIND.market_state ? "kw_market" : "kw_theme";
  return decodeLabel(domain, categoryCode) ?? String(categoryCode);
}

interface DbTopicRow extends QueryResultRow {
  topic_kind: number | string;
  industry_id: string | null;
  category_code: number | string | null;
  industry_label: string | null;
  sector_label: string | null;
  is_industry: boolean | null;
  n_keywords: number | string | null;
  first_date: Date | string | null;
  last_date: Date | string | null;
  articles_total: number | string | null;
  underlying_basis: string | null;
  link_corr: number | string | null;
  link_n: number | string | null;
  n_bursts: number | string | null;
  burst_abs_ret: number | string | null;
  other_abs_ret: number | string | null;
}

interface DbSpanRow extends QueryResultRow {
  first_date: Date | string | null;
  last_date: Date | string | null;
  n_days: number | string | null;
  covered_days: string[] | null;
}

/** GET /api/text/news-topics/topics — every topic of the panel with its
 *  vocabulary size, underlying basis and trailing-year mapping quality. */
export async function getNewsTopics(): Promise<NewsTopicsResponse> {
  const [topicRows, spanRows] = await Promise.all([
    querySqlView<DbTopicRow>(VIEW_ROOT + "topics", {
      ctes: SCOPED_CTES(),
      scope_days: SCOPE_DAYS,
    }),
    querySqlView<DbSpanRow>(VIEW_ROOT + "span", {}),
  ]);
  const topics: NewsTopic[] = topicRows.map((r) => {
    const kind = toNum(r.topic_kind) ?? 0;
    const categoryCode = toNum(r.category_code);
    return {
      topic_kind: kind,
      industry_id: r.industry_id,
      category_code: categoryCode,
      label: topicLabel(kind, r.industry_label, categoryCode, r.industry_id),
      sector_label: r.sector_label,
      is_industry: r.is_industry,
      n_keywords: toNum(r.n_keywords),
      first_date: r.first_date == null ? null : formatDate(r.first_date),
      last_date: r.last_date == null ? null : formatDate(r.last_date),
      articles_total: toNum(r.articles_total),
      underlying_basis: toBasis(r.underlying_basis),
      link_corr: toNum(r.link_corr),
      link_n: toNum(r.link_n),
      n_bursts: toNum(r.n_bursts),
      burst_abs_move: toNum(r.burst_abs_ret),
      other_abs_move: toNum(r.other_abs_ret),
    };
  });
  const span = spanRows[0];
  return {
    topics,
    first_date: span?.first_date == null ? null : formatDate(span.first_date),
    last_date: span?.last_date == null ? null : formatDate(span.last_date),
    n_days: span ? toNum(span.n_days) : null,
    days: span?.covered_days ?? [],
  };
}

interface DbTrendingRow extends QueryResultRow {
  topic_kind: number | string;
  industry_id: string | null;
  category_code: number | string | null;
  industry_label: string | null;
  sector_label: string | null;
  n_articles: number | string;
  n_mentions: number | string;
  n_keywords: number | string;
  share: number | string | null;
  base_articles: number | string | null;
  z: number | string | null;
  share_z: number | string | null;
  trend_level: number | string;
  streak_days: number | string;
  n_up_articles: number | string | null;
  n_dn_articles: number | string | null;
  ret: number | string | null;
  ret_next: number | string | null;
  underlying_basis: string | null;
  link_corr: number | string | null;
  link_n: number | string | null;
}

interface DbDayRow extends QueryResultRow {
  date: Date | string;
  latest_date: Date | string | null;
  n_articles: number | string | null;
  n_keywords: number | string | null;
  n_topics: number | string | null;
  base_articles: number | string | null;
  day_z: number | string | null;
  index_ret: number | string | null;
  index_ret_next: number | string | null;
}

/** GET /api/text/news-topics/trending?date=&kinds=&min_level= — one
 *  trading day's trending topics (default day: the ledger's latest). */
export async function getNewsTrending(
  req: Request,
): Promise<NewsTrendingResponse> {
  const date = parseDateParam(
    typeof req.query.date === "string" ? req.query.date : undefined,
    "date",
  );
  const kinds = parseKindList(
    typeof req.query.kinds === "string" ? req.query.kinds : undefined,
  );
  const minLevel = parseMinLevel(
    typeof req.query.min_level === "string" ? req.query.min_level : undefined,
  );
  const [trendRows, dayRows] = await Promise.all([
    querySqlView<DbTrendingRow>(VIEW_ROOT + "trending", {
      ctes: SCOPED_CTES(),
      date,
      scope_days: SCOPE_DAYS,
      kinds,
      min_level: minLevel,
    }),
    querySqlView<DbDayRow>(VIEW_ROOT + "day", {
      date,
      index_code: MARKET_INDEX_CODE,
    }),
  ]);
  const rows: NewsTrendingRow[] = trendRows.map((r) => {
    const kind = toNum(r.topic_kind) ?? 0;
    const categoryCode = toNum(r.category_code);
    return {
      topic_kind: kind,
      industry_id: r.industry_id,
      category_code: categoryCode,
      label: topicLabel(kind, r.industry_label, categoryCode, r.industry_id),
      sector_label: r.sector_label,
      n_articles: toNum(r.n_articles) ?? 0,
      n_mentions: toNum(r.n_mentions) ?? 0,
      n_keywords: toNum(r.n_keywords) ?? 0,
      share: toNum(r.share),
      base_articles: toNum(r.base_articles),
      z: toNum(r.z),
      share_z: toNum(r.share_z),
      trend_level: toNum(r.trend_level) ?? 0,
      streak_days: toNum(r.streak_days) ?? 0,
      n_up_articles: toNum(r.n_up_articles),
      n_dn_articles: toNum(r.n_dn_articles),
      ret: toNum(r.ret),
      ret_next: toNum(r.ret_next),
      underlying_basis: toBasis(r.underlying_basis),
      link_corr: toNum(r.link_corr),
      link_n: toNum(r.link_n),
    };
  });
  const dayRow = dayRows[0];
  // the ledger holds no row for the requested date -> no day reading
  const hasDay = dayRow != null && dayRow.n_articles != null;
  const day: NewsTopicDay | null = hasDay ? {
    date: formatDate(dayRow.date),
    n_articles: toNum(dayRow.n_articles) ?? 0,
    n_keywords: toNum(dayRow.n_keywords) ?? 0,
    n_topics: toNum(dayRow.n_topics) ?? 0,
    base_articles: toNum(dayRow.base_articles),
    day_z: toNum(dayRow.day_z),
    index_ret: toNum(dayRow.index_ret),
    index_ret_next: toNum(dayRow.index_ret_next),
  } : null;
  return {
    date: dayRow == null ? (date ?? "") : formatDate(dayRow.date),
    latest_date: dayRow?.latest_date == null
      ? null
      : formatDate(dayRow.latest_date),
    day,
    rows,
  };
}

interface DbCalendarRow extends QueryResultRow {
  date: Date | string;
  n_topics: number | string;
  max_level: number | string | null;
}

/** GET /api/text/news-topics/calendar?kinds=&min_level=&topic_keys= — the
 *  DAY CALENDAR of the trending list: the trading days that hold topics at
 *  or above the minimum trend level inside the kinds and the topic set,
 *  with the day's topic count and highest rung (the date strip's dots —
 *  the same scope as the trending list, without its date). */
export async function getNewsTopicCalendar(
  req: Request,
): Promise<NewsTopicCalendarResponse> {
  const raw = (name: string): string | undefined =>
    typeof req.query[name] === "string" ? req.query[name] : undefined;
  const kinds = parseKindList(raw("kinds"));
  const minLevel = parseMinLevel(raw("min_level"));
  const topicKeys = parseKeyList(raw("topic_keys"));
  const dbRows = await querySqlView<DbCalendarRow>(
    VIEW_ROOT + "calendar",
    { kinds, min_level: minLevel, topic_keys: topicKeys },
  );
  const days: NewsTopicCalendarDay[] = dbRows.map((r) => ({
    date: formatDate(r.date),
    n_topics: toNum(r.n_topics) ?? 0,
    max_level: toNum(r.max_level) ?? 0,
  }));
  return { kinds, min_level: minLevel, topic_keys: topicKeys, days };
}

interface DbKeywordRow extends QueryResultRow {
  keyword: string;
  n_articles: number | string | null;
  n_mentions: number | string | null;
  base_articles: number | string | null;
  z: number | string | null;
  map_kind: number | string | null;
  map_industry_id: string | null;
  map_category_code: number | string | null;
  map_industry_label: string | null;
}

/** GET /api/text/news-topics/keywords?topic_kind=&industry_id=|
 *  category_code=&date= — one topic's whole vocabulary with the day's
 *  counts and every other topic each keyword also maps to. */
export async function getNewsTopicKeywords(
  req: Request,
): Promise<NewsTopicKeywordsResponse> {
  const ref: TopicRef = parseTopicRef(req);
  const date = parseDateParam(
    typeof req.query.date === "string" ? req.query.date : undefined,
    "date",
  );
  const dbRows = await querySqlView<DbKeywordRow>(VIEW_ROOT + "keywords", {
    ctes: sqlFrag(newsTopicCtes()),
    date,
    topic_kind: ref.topic_kind,
    topic_key: ref.topic_key,
  });
  // one output row per keyword; the mapping columns repeat per keyword
  // (one line per mapped category) and fold into `maps_to`
  const byKeyword = new Map<string, NewsTopicKeywordRow>();
  let ownLabel: string | null = null;
  for (const r of dbRows) {
    let row = byKeyword.get(r.keyword);
    if (row == null) {
      row = {
        keyword: r.keyword,
        n_articles: toNum(r.n_articles),
        n_mentions: toNum(r.n_mentions),
        base_articles: toNum(r.base_articles),
        z: toNum(r.z),
        maps_to: [],
      };
      byKeyword.set(r.keyword, row);
    }
    const mapKind = toNum(r.map_kind);
    if (mapKind == null) continue;
    const mapCode = toNum(r.map_category_code);
    if (mapKind === ref.topic_kind
        && r.map_industry_id === ref.industry_id
        && mapCode === ref.category_code) {
      ownLabel = r.map_industry_label;
    }
    const mapsTo: NewsTopicKeywordMapsTo = {
      topic_kind: mapKind,
      industry_id: r.map_industry_id,
      category_code: mapCode,
      label: topicLabel(mapKind, r.map_industry_label, mapCode, r.map_industry_id),
    };
    if (!row.maps_to.some((m) => m.topic_kind === mapsTo.topic_kind
        && m.industry_id === mapsTo.industry_id
        && m.category_code === mapsTo.category_code)) {
      row.maps_to.push(mapsTo);
    }
  }
  return {
    topic_kind: ref.topic_kind,
    industry_id: ref.industry_id,
    category_code: ref.category_code,
    label: topicLabel(ref.topic_kind, ownLabel, ref.category_code, ref.industry_id),
    date,
    rows: [...byKeyword.values()],
  };
}
