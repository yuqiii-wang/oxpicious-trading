/**
 * Trending Topics — the evidence readers (text.news_topics): one topic's
 * daily series (the panel row beside the underlying's LIVE same-day and
 * next-day return — the page's chart) and the EVIDENCE LADDER (what an
 * increment of a given size meant for the underlying's move, over one
 * topic or a whole kind pooled — the table behind the page's "the move
 * grows with the increment" claim). Both open with the shared underlying
 * block (./underlying.ts — newsTopicCtes).
 */
import type { Request } from "express";
import type { QueryResultRow } from "pg";
import { formatDate, toNum } from "@api/lib/db";
import { HttpError } from "@api/lib/http";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import type {
  NewsTopicBasis,
  NewsTopicLadderResponse,
  NewsTopicLadderRow,
  NewsTopicSeriesResponse,
  NewsTopicSeriesRow,
} from "@shared/types";
import {
  BIG_MOVE,
  NEWS_TOPIC_KIND,
  newsTopicCtes,
  parseKindList,
  parseTopicRef,
} from "./underlying.js";
import type { TopicRef } from "./underlying.js";
import { topicLabel } from "./panel.js";

const VIEW_ROOT = "data_viz/api/services/text/news-topics/evidence/";

const BASES: ReadonlySet<string> = new Set<NewsTopicBasis>([
  "composite", "mapped_index", "mapped_etf", "market",
]);

function toBasis(raw: string | null): NewsTopicBasis | null {
  return raw != null && BASES.has(raw) ? (raw as NewsTopicBasis) : null;
}

/** The topic's display name for a response header: the industry's
 *  stats.sec_classification label (one small query), else the kw_market
 *  / kw_theme label from the label-code mirror. */
export async function topicName(ref: TopicRef): Promise<string> {
  let industryLabel: string | null = null;
  if (ref.topic_kind === NEWS_TOPIC_KIND.industry) {
    const rows = await querySqlView<{ label: string | null }>(
      VIEW_ROOT + "name",
      { industry_id: ref.industry_id },
    );
    industryLabel = rows[0]?.label ?? null;
  }
  return topicLabel(ref.topic_kind, industryLabel, ref.category_code, ref.industry_id);
}

interface DbSeriesRow extends QueryResultRow {
  date: Date | string;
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
}

/** GET /api/text/news-topics/series?topic_kind=&industry_id=|
 *  category_code= — one topic over the panel's whole span. */
export async function getNewsTopicSeries(
  req: Request,
): Promise<NewsTopicSeriesResponse> {
  const ref = parseTopicRef(req);
  const [dbRows, label] = await Promise.all([
    querySqlView<DbSeriesRow>(VIEW_ROOT + "series", {
      ctes: sqlFrag(newsTopicCtes({ topicScope: true })),
      topic_kind: ref.topic_kind,
      topic_key: ref.topic_key,
    }),
    topicName(ref),
  ]);
  const rows: NewsTopicSeriesRow[] = dbRows.map((r) => ({
    date: formatDate(r.date),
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
  }));
  const basis = rows.find((r) => r.underlying_basis != null)?.underlying_basis ?? null;
  return {
    topic_kind: ref.topic_kind,
    industry_id: ref.industry_id,
    category_code: ref.category_code,
    label,
    underlying_basis: basis,
    rows,
  };
}

interface DbLadderRow extends QueryResultRow {
  bin: number | string;
  n: number | string;
  mean_abs_ret: number | string | null;
  p_big: number | string | null;
  mean_ret: number | string | null;
}

/** GET /api/text/news-topics/ladder[?topic_kind=&industry_id=|
 *  category_code=] — the evidence ladder of one topic; topic_kind alone
 *  pools every topic of that kind; no topic_kind pools the industry
 *  topics. */
export async function getNewsTopicLadder(
  req: Request,
): Promise<NewsTopicLadderResponse> {
  const q = req.query;
  const rawKind = typeof q.topic_kind === "string" ? q.topic_kind : "";
  const hasIdentity =
    (typeof q.industry_id === "string" && q.industry_id !== "")
    || (typeof q.category_code === "string" && q.category_code !== "");
  let ref: TopicRef | null = null;
  let kind: number | null = NEWS_TOPIC_KIND.industry;
  if (hasIdentity) {
    ref = parseTopicRef(req);
    kind = ref.topic_kind;
  } else if (rawKind !== "") {
    const kinds = parseKindList(rawKind);
    if (kinds.length !== 1) {
      throw HttpError.invalidParam(
        "topic_kind", "name ONE kind to pool, or address one topic");
    }
    kind = kinds[0];
  }
  const rawBig = typeof q.big_move === "string" ? q.big_move : "";
  const bigMove = rawBig === "" ? BIG_MOVE : Number(rawBig);
  if (!Number.isFinite(bigMove) || bigMove <= 0 || bigMove > 0.5) {
    throw HttpError.invalidParam("big_move", "must be a return in (0, 0.5], e.g. 0.02");
  }
  // the ladder carries no name query: the page already holds the topic's
  // label from its series response
  const dbRows = await querySqlView<DbLadderRow>(VIEW_ROOT + "ladder", {
    ctes: sqlFrag(newsTopicCtes({ topicScope: true })),
    topic_kind: kind,
    topic_key: ref?.topic_key ?? null,
    big_move: bigMove,
  });
  const rows: NewsTopicLadderRow[] = dbRows.map((r) => ({
    bin: toNum(r.bin) ?? 0,
    n: toNum(r.n) ?? 0,
    mean_abs_ret: toNum(r.mean_abs_ret),
    p_big: toNum(r.p_big),
    mean_ret: toNum(r.mean_ret),
  }));
  return {
    topic_kind: kind,
    industry_id: ref?.industry_id ?? null,
    category_code: ref?.category_code ?? null,
    big_move: bigMove,
    rows,
  };
}
