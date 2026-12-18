/**
 * Trending Topics — the shared SQL of the keyword-presence panel readers
 * (text.news_topics, built by text.news_topics): the UNDERLYING CTE block
 * every panel view opens with, the topic-kind codes, and the topic
 * reference parser.
 *
 * THE UNDERLYING. The panel stores no return — a topic's underlying move
 * is joined live, per topic kind:
 *   - industry topics: the industry composite (stats.industry_basic_stats,
 *     pool 'all' = the mean close over the industry's member indices);
 *     an industry WITHOUT a composite reads the equal-weight mean return
 *     of its mapped securities instead (index codes, else ETF codes —
 *     basis 'mapped_index' / 'mapped_etf'), so a mapped security always
 *     has a price change to set beside the increment;
 *   - market-state / theme topics: the SSE Composite (basis 'market').
 * `ret` is the same-day return, `ret_next` the NEXT trading day's (shown
 * to make the "no forward relation" finding visible, never as a signal).
 *
 * `link` is each topic's measured mapping quality over the trailing
 * LINK_DAYS calendar days: corr(z, |ret|) — how tightly the presence
 * increment tracks the underlying's move SIZE — and the mean absolute
 * move on its burst days against its other days.
 *
 * The block is a FRAGMENT (sqlFrag — no bound values): its two
 * constants ride as literals, from the label-code mirror and the
 * pipeline's calendar index.
 */
import type { Request } from "express";
import { HttpError } from "@api/lib/http";
import { LABEL_CODE } from "@api/services/infra/label-codes.js";

/** 'news_topic_kind' codes (the label-code mirror of static.label_dim). */
export const NEWS_TOPIC_KIND = {
  industry: LABEL_CODE.news_topic_kind.industry,
  market_state: LABEL_CODE.news_topic_kind.market_state,
  theme: LABEL_CODE.news_topic_kind.theme,
} as const;

/** 'news_trend_level' codes. */
export const NEWS_TREND_LEVEL = {
  none: LABEL_CODE.news_trend_level.none,
  elevated: LABEL_CODE.news_trend_level.elevated,
  burst: LABEL_CODE.news_trend_level.burst,
  strong: LABEL_CODE.news_trend_level.strong,
} as const;

/** The pipeline's calendar index (text/news_topics/config.py
 *  CALENDAR_INDEX_CODE) — the market underlying. */
export const MARKET_INDEX_CODE = "000001";

/** Trailing calendar days of the per-topic link statistics. */
export const LINK_DAYS = 365;

/** Minimum paired days a link statistic needs (else NULL). */
export const MIN_LINK_N = 60;

/** A same-day underlying move of at least this size "confirms" the
 *  increment — the presentation threshold of the page (the evidence
 *  ladder's step). */
export const BIG_MOVE = 0.02;

/** How many calendar days of bars a date-scoped block loads behind the
 *  ledger's latest day — the link window plus slack. */
export const SCOPE_DAYS = LINK_DAYS + 55;

/**
 * The shared CTE block (mkt / comp / need / fb / codes / und / lab /
 * link) — opens a view's WITH; a view appends its own CTEs after it.
 *
 * `dateScope`: a view that needs only the trailing year plus ONE viewed
 * trading day (the day's trending list, the topic registry) defines a
 * `win` CTE BEFORE the block — `win(at, since)` — and the block bounds
 * every bar scan to `since` plus a 10-day island around `at`. The bar
 * windows then run on a year of rows instead of the whole history.
 *
 * `topicScope`: the view defines `aim(topic_kind, topic_key)` before the
 * block — one topic, or NULLs for a pooled scope — and the block loads
 * only the bars that scope's underlying needs: the industry composite
 * and the mapped fallback for industry topics (one industry when aimed),
 * the market index for the other kinds (one code when aimed). A topic's
 * series and its ladder then cost a few thousand rows, not every
 * industry's.
 *
 * Param parsers of the panel's readers ride at the bottom: the topic
 * reference, the date, the kinds list, the minimum trend level and the
 * topic-key list (the calendar's scope).
 */
export function newsTopicCtes(
  opts: { dateScope?: boolean; topicScope?: boolean } = {},
): string {
  const poolAll = LABEL_CODE.pool_size.all;
  const aggSrcAll = LABEL_CODE.aggregation_src.all;
  const industry = NEWS_TOPIC_KIND.industry;
  const barDate = opts.dateScope
    ? `AND (b.date >= (SELECT since FROM win)
                OR b.date BETWEEN (SELECT at FROM win) - 10
                              AND (SELECT at FROM win) + 10)`
    : "";
  const aimKind = "(SELECT topic_kind FROM aim)";
  const aimKey = "(SELECT topic_key FROM aim)";
  // which arms a scoped block still loads: the composite and the mapped
  // fallback serve industry topics, the market index the other kinds
  const compAim = opts.topicScope
    ? `AND (${aimKind} IS NULL OR ${aimKind} = ${industry})
       AND (${aimKey} IS NULL OR b.industry_id = ${aimKey})`
    : "";
  const needAim = opts.topicScope
    ? `AND (${aimKind} IS NULL OR ${aimKind} = ${industry})
       AND (${aimKey} IS NULL OR c.industry_id = ${aimKey})`
    : "";
  const aimCodes = opts.topicScope
    ? `AND (${aimKind} IS NULL OR topic_kind = ${aimKind})
       AND (${aimKey} IS NULL OR category_code::TEXT = ${aimKey})`
    : "";
  return `
-- the SSE Composite: the market underlying of the market-state / theme
-- topics; ret = same-day return, ret_next = the NEXT trading day's.
-- Every bar column is cast to float8 and projected NARROW (a
-- materialized CTE — the planner would otherwise sort the composite's
-- 177k wide NUMERIC rows, ~450 ms) before its window pass.
mkt AS (
    SELECT date, close,
           close / lag(close) OVER (ORDER BY date) - 1        AS ret,
           lead(close) OVER (ORDER BY date) / close - 1       AS ret_next
    FROM (SELECT b.date, b.close::float8 AS close
          FROM stats.index_basic_stats b
          WHERE b.code = '${MARKET_INDEX_CODE}' AND b.close IS NOT NULL
          ${barDate}) b
),
-- the industry composite: the mean close over the industry's member
-- indices (stats.industry_basic_stats, pool 'all', aggregation_src 'all'
-- = the composite row; the per-source margin rows carry NULL mean_close)
comp_px AS MATERIALIZED (
    SELECT b.industry_id, b.date, b.mean_close::float8 AS close
    FROM stats.industry_basic_stats b
    WHERE b.pool_size = ${poolAll} AND b.aggregation_src = ${aggSrcAll}
      AND b.mean_close IS NOT NULL
    ${barDate}
    ${compAim}
),
comp AS (
    SELECT industry_id, date,
           close / lag(close) OVER (PARTITION BY industry_id ORDER BY date) - 1   AS ret,
           lead(close) OVER (PARTITION BY industry_id ORDER BY date) / close - 1  AS ret_next
    FROM comp_px
),
-- the industries that HAVE a composite (read off the narrow projection
-- — a cheap scan, never the windowed comp)
has_comp AS MATERIALIZED (
    SELECT DISTINCT industry_id FROM comp_px
),
-- industries WITHOUT a composite: the securities their topic maps to
-- (stats.sec_classification) — the index codes, else the ETF codes
-- (active, never the synthetic DUMMY composite rows); materialized so
-- the two bar arms below read it once
need AS MATERIALIZED (
    SELECT c.industry_id, c.type, c.code
    FROM stats.sec_classification c
    WHERE c.type = 'index' AND c.is_active AND NOT c.is_dummy
      AND NOT EXISTS (SELECT 1 FROM has_comp h WHERE h.industry_id = c.industry_id)
      ${needAim}
    UNION ALL
    SELECT c.industry_id, c.type, c.code
    FROM stats.sec_classification c
    WHERE c.type = 'etf' AND c.is_active
      AND NOT EXISTS (SELECT 1 FROM has_comp h WHERE h.industry_id = c.industry_id)
      AND NOT EXISTS (
          SELECT 1 FROM stats.sec_classification c2
          WHERE c2.industry_id = c.industry_id AND c2.type = 'index'
            AND c2.is_active AND NOT c2.is_dummy)
      ${needAim}
),
-- their equal-weight mean return per industry and day (ETF bars carry
-- the exchange pct_change; an index return is close over prior close)
fb AS (
    SELECT b.industry_id, b.type, b.date,
           avg(b.ret) AS ret, avg(b.ret_next) AS ret_next
    FROM (
        SELECT n.industry_id, n.type, n.code, i.date,
               i.close / lag(i.close) OVER (PARTITION BY n.code ORDER BY i.date) - 1   AS ret,
               lead(i.close) OVER (PARTITION BY n.code ORDER BY i.date) / i.close - 1  AS ret_next
        FROM need n
        JOIN (SELECT b.code, b.date, b.close::float8 AS close
              FROM stats.index_basic_stats b
              WHERE b.close IS NOT NULL
              ${barDate}) i ON i.code = n.code
        WHERE n.type = 'index'
        UNION ALL
        SELECT n.industry_id, n.type, n.code, e.date,
               e.pct_change,
               lead(e.pct_change) OVER (PARTITION BY n.code ORDER BY e.date)
        FROM need n
        JOIN (SELECT b.code, b.date, b.pct_change::float8 / 100 AS pct_change
              FROM stats.etf_basic_stats b
              WHERE b.close IS NOT NULL
              ${barDate}) e ON e.code = n.code
        WHERE n.type = 'etf'
    ) b
    GROUP BY 1, 2, 3
),
-- every market-state / theme topic the panel holds (data-defined)
codes AS (
    SELECT DISTINCT topic_kind, category_code
    FROM text.news_topic_presence
    WHERE topic_kind IN (${NEWS_TOPIC_KIND.market_state}, ${NEWS_TOPIC_KIND.theme})
    ${aimCodes}
),
-- the UNDERLYING per topic and day, on the panel's own flattened topic
-- key (COALESCE(industry_id, category_code::TEXT) — the table's
-- unique-index identity)
und AS (
    SELECT ${NEWS_TOPIC_KIND.industry}::smallint AS topic_kind,
           industry_id AS topic_key, date, ret, ret_next,
           'composite'::text AS basis
    FROM comp
    UNION ALL
    SELECT ${NEWS_TOPIC_KIND.industry}::smallint, industry_id, date, ret, ret_next,
           'mapped_' || type
    FROM fb
    UNION ALL
    SELECT c.topic_kind, c.category_code::text, m.date, m.ret, m.ret_next,
           'market'::text
    FROM codes c
    CROSS JOIN mkt m
),
-- the industry names (one row per keyword-mapped industry)
lab AS (
    SELECT industry_id,
           max(industry_label)                AS label,
           max(sector_label)                  AS sector_label,
           bool_or(is_industry_not_strategy)  AS is_industry,
           count(*) FILTER (WHERE type = 'stock' AND is_active) AS n_stocks
    FROM stats.sec_classification
    GROUP BY 1
),
-- each topic's measured mapping quality over the trailing LINK_DAYS
link AS (
    SELECT p.topic_kind, COALESCE(p.industry_id, p.category_code::TEXT) AS topic_key,
           round(corr(p.z, abs(u.ret))::numeric, 4)                     AS link_corr,
           count(*)                                                      AS link_n,
           count(*) FILTER (WHERE p.trend_level >= ${NEWS_TREND_LEVEL.burst}) AS n_bursts,
           round((avg(abs(u.ret)) FILTER (WHERE p.trend_level >= ${NEWS_TREND_LEVEL.burst}) * 100)::numeric, 3) AS burst_abs_ret,
           round((avg(abs(u.ret)) FILTER (WHERE p.trend_level < ${NEWS_TREND_LEVEL.burst}) * 100)::numeric, 3)  AS other_abs_ret
    FROM text.news_topic_presence p
    JOIN und u
      ON u.topic_kind = p.topic_kind
     AND u.topic_key = COALESCE(p.industry_id, p.category_code::TEXT)
     AND u.date = p.date
    WHERE p.date >= (SELECT max(date) FROM text.news_topic_days) - ${LINK_DAYS}::int
      AND p.z IS NOT NULL AND u.ret IS NOT NULL
    GROUP BY 1, 2
    HAVING count(*) >= ${MIN_LINK_N}::int
)`;
}

/** A topic's address: its kind plus the identity column of that kind
 *  (industry_id for kind 0, the kw_market / kw_theme category_code for
 *  kinds 1-2). `topic_key` is the panel's flattened identity. */
export interface TopicRef {
  topic_kind: number;
  industry_id: string | null;
  category_code: number | null;
  topic_key: string;
}

function intParam(
  raw: string | undefined,
  name: string,
): number | null {
  if (raw == null || raw === "") return null;
  if (!/^-?\d{1,9}$/.test(raw)) {
    throw HttpError.invalidParam(name, "must be an integer");
  }
  return Number(raw);
}

/** Parse ?topic_kind=&industry_id=&category_code= into a topic
 *  reference — the kind decides which identity column is required. */
export function parseTopicRef(req: Request): TopicRef {
  const q = req.query;
  const kind = intParam(
    typeof q.topic_kind === "string" ? q.topic_kind : undefined,
    "topic_kind",
  );
  const industryId =
    typeof q.industry_id === "string" && q.industry_id !== ""
      ? q.industry_id
      : null;
  const categoryCode = intParam(
    typeof q.category_code === "string" ? q.category_code : undefined,
    "category_code",
  );
  const kinds = Object.values(NEWS_TOPIC_KIND) as number[];
  if (kind == null || !kinds.includes(kind)) {
    throw HttpError.invalidParam(
      "topic_kind", "must be 0 (industry), 1 (market_state) or 2 (theme)");
  }
  if (kind === NEWS_TOPIC_KIND.industry) {
    if (industryId == null) {
      throw HttpError.invalidParam(
        "industry_id", "an industry topic is addressed by its industry_id");
    }
    return { topic_kind: kind, industry_id: industryId, category_code: null,
             topic_key: industryId };
  }
  if (categoryCode == null) {
    throw HttpError.invalidParam(
      "category_code",
      "a market-state / theme topic is addressed by its category_code");
  }
  return { topic_kind: kind, industry_id: null, category_code: categoryCode,
           topic_key: String(categoryCode) };
}

/** Parse a YYYY-MM-DD date param (empty / absent = NULL). */
export function parseDateParam(
  raw: string | undefined,
  name: string,
): string | null {
  if (raw == null || raw === "") return null;
  if (!/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
    throw HttpError.invalidParam(name, "must be a YYYY-MM-DD date");
  }
  return raw;
}

/** Parse a comma-separated int list ("0,1,2") — the kinds filter. */
export function parseKindList(raw: string | undefined): number[] {
  if (raw == null || raw === "") {
    return Object.values(NEWS_TOPIC_KIND) as number[];
  }
  const kinds = raw.split(",").map((s) => intParam(s.trim(), "kinds"));
  const allowed = Object.values(NEWS_TOPIC_KIND) as number[];
  if (kinds.some((k) => k == null || !allowed.includes(k))) {
    throw HttpError.invalidParam(
      "kinds", "must be a comma list of 0 (industry), 1 (market_state), 2 (theme)");
  }
  return kinds as number[];
}

/** Parse the minimum trend level (empty / absent = elevated) — the rung
 *  the trending list and its calendar count from. */
export function parseMinLevel(raw: string | undefined): number {
  if (raw == null || raw === "") return NEWS_TREND_LEVEL.elevated;
  const level = intParam(raw, "min_level");
  const levels = Object.values(NEWS_TREND_LEVEL) as number[];
  if (level == null || !levels.includes(level)) {
    throw HttpError.invalidParam(
      "min_level", "must be 0 (none), 1 (elevated), 2 (burst) or 3 (strong)");
  }
  return level;
}

/** Parse a comma-separated topic-key list — the panel's flattened topic
 *  identity (an industry_id, or a kw_market / kw_theme category code as
 *  text). Empty / absent = NULL (unscoped). */
export function parseKeyList(raw: string | undefined): string[] | null {
  if (raw == null || raw === "") return null;
  const keys = raw.split(",").map((s) => s.trim());
  if (keys.some((k) => !/^[A-Za-z0-9_]{1,64}$/.test(k))) {
    throw HttpError.invalidParam(
      "topic_keys", "must be a comma list of industry ids or category codes");
  }
  return keys;
}
