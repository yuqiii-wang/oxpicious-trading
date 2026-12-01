/**
 * GET /src-data-audit — source-data coverage audit per member (security,
 * news pipeline source, AI daily store) with the live last_date
 * re-derivation from the source tables.
 * Full route docs: see index.ts.
 */

import { Router, type Request, type Response } from "express";
import { HttpError, intParam, strParam, wrapAsync } from "../../lib/http.js";
import {
  queryRows,
} from "../../services/infra/db.service.js";
import { querySqlView, renderSqlView, sqlFrag } from "@api/lib/sql-views";
import {
  decodeLabel,
  encodeLabelParam,
  LABEL_CODE,
  labelDecodeSql,
} from "../../services/infra/label-codes.js";

const router = Router();

/** Live last_date re-derivation per served type. The audit table stores
 *  coverage as of the last build, so its last_date goes stale the moment
 *  new source data lands; each CTE below re-checks the latest data per
 *  member code from the SAME source tables the writers count:
 *    index → stats.index_identity (plain identity MAX — the index writer's
 *            coverage source),
 *    etf   → stats.etf_identity   (plain identity MAX — the ETF build's
 *            fetch_per_code_day_stats source),
 *    stock → stats.stock_basic_stats WHERE close IS NOT NULL — NOT plain
 *            stock_identity: the streamer writes an identity row per
 *            listed stock per trading day even pre-open / suspended (no
 *            quote), which would overstate freshness (~20% of codes).
 *    news  → text.news grouped by source (the audit's news rows are keyed
 *            by text.news.source — one row per news pipeline source).
 *    ai_daily → the AI daily flow's two dated stores: the answers
 *            (text.news source 'ai_daily') and the Q&A (llm.llm_qa
 *            category market_daily, by Shanghai qa day — qa_date is
 *            Asia/Shanghai midnight). The 'refs' member has no live row
 *            (reference hits are dated by each article's publish date) and
 *            falls back to the stored audit value. Member codes mirror
 *            builds/text/src_data_audit.py.
 *  Only the SERVED types' CTEs are built (the stock one scans the full
 *  basic_stats table), so a filtered fetch never pays for the others. */
const AUDIT_TYPES = ["index", "etf", "stock", "news", "ai_daily"] as const;
type AuditType = (typeof AUDIT_TYPES)[number];

const AUDIT_LIVE_LAST_DATE: Record<
  AuditType,
  { cte: string; cteName: string; typeCode: number }
> = {
  index: {
    cte: `li AS (SELECT code, MAX(date)::text AS last_date
                   FROM stats.index_identity GROUP BY code)`,
    cteName: "li",
    typeCode: LABEL_CODE.src_type.index,
  },
  etf: {
    cte: `le AS (SELECT code, MAX(date)::text AS last_date
                   FROM stats.etf_identity GROUP BY code)`,
    cteName: "le",
    typeCode: LABEL_CODE.src_type.etf,
  },
  stock: {
    cte: `ls AS (SELECT code, MAX(date)::text AS last_date
                   FROM stats.stock_basic_stats
                  WHERE close IS NOT NULL GROUP BY code)`,
    cteName: "ls",
    typeCode: LABEL_CODE.src_type.stock,
  },
  news: {
    cte: `ln AS (SELECT source AS code, MAX(date)::text AS last_date
                   FROM text.news GROUP BY source)`,
    cteName: "ln",
    typeCode: LABEL_CODE.src_type.news,
  },
  ai_daily: {
    cte: `lad AS (SELECT 'ai_daily'::text AS code, MAX(date)::text AS last_date
                    FROM text.news WHERE source = 'ai_daily'
                   UNION ALL
                   SELECT 'qa', MAX((qa_date AT TIME ZONE 'Asia/Shanghai')::date)::text
                     FROM llm.llm_qa WHERE category = 'market_daily')`,
    cteName: "lad",
    typeCode: LABEL_CODE.src_type.ai_daily,
  },
};

/** GET /api/monitor/src-data-audit?src_type=index|etf|stock|news|ai_daily|all&q=&limit=
 *  — the source-data coverage audit
 *  (monitor.src_data_audit: n_days / first_date per (src_type, code),
 *  written by the classification + ETF builds for the security rows and
 *  by builds.text for the news / ai_daily rows).
 *  last_date is re-derived per member at query time from the source
 *  tables (see AUDIT_LIVE_LAST_DATE), so every refresh reflects the data
 *  that actually arrived; codes with no live rows (JSON-only indices,
 *  the ai_daily 'refs' member) fall back to the stored audit value.
 *  src_type filters the SMALLINT label-code column (domain 'src_type' —
 *  the param is encoded via the label-code contract, rows decode at this
 *  boundary); q narrows by code substring or display name (the row's own
 *  name for the news / ai_daily rows, else stats.sec_classification — one
 *  row per code, primary-parent row preferred). Ordered src_type, code
 *  for a stable listing; per-type row counts (decoded keys) ride along
 *  for the header. */
interface SrcDataAuditRow {
  src_type: number;
  code: string;
  exchange: string | null;
  board: number | null;
  n_days: number;
  first_date: string | null;
  last_date: string | null;
  updated_at: Date;
  name: string | null;
}

export interface SrcDataAuditEntry {
  srcType: string;
  code: string;
  name: string | null;
  exchange: string | null;
  /** Decoded board label (board label-code domain): MAIN | STAR | GEM |
   *  BSE — stock rows only, null for every other row. */
  board: string | null;
  nDays: number;
  firstDate: string | null;
  lastDate: string | null;
  updatedAt: string;
}

export interface SrcDataAuditResponse {
  success: true;
  generatedAt: string;
  /** Total rows per src_type (decoded label keys, unfiltered — the
   *  header's counts). */
  counts: Record<string, number>;
  rows: SrcDataAuditEntry[];
}

router.get("/src-data-audit", wrapAsync(async (req: Request, res: Response) => {
  const srcTypeRaw = strParam(req, "src_type") ?? "";
  const q = strParam(req, "q") ?? "";
  // Cap sits above the full universe (~20k rows) so the UI can fetch one
  // src_type COMPLETE — a "check" table that silently truncates is useless.
  const limit = intParam(req, "limit", { default: 20000, clamp: [1, 20000] });
  // "all" (or omitted) → no src_type filter; anything else must decode to
  // a 'src_type' label code — a bad value is a 400, not a silent "all".
  const unfiltered = srcTypeRaw === "all" || srcTypeRaw === "";
  const srcTypeCode = unfiltered ? null : encodeLabelParam("src_type", srcTypeRaw);
  if (!unfiltered && srcTypeCode === null) {
    throw new HttpError(
      400,
      "INVALID_PARAM",
      "query param 'src_type' must be index | etf | stock | news | ai_daily | all",
    );
  }
  // queryRows routes through the replica-lag probe + primary failover —
  // a rebuilding / replaying replica must 500 this page.
  const countsRows = await querySqlView<{ src_type: number; n: string }>(
    "data_viz/api/routes/monitor/src_audit_counts",
  );
  const counts: Record<string, number> = {};
  for (const r of countsRows) {
    const label = decodeLabel("src_type", r.src_type);
    if (label != null) counts[label] = Number(r.n);
  }
  // Live last_date CTEs for the served types only ($4.. guard each join
  // to its own src_type — bare 6-digit codes exist in BOTH the index and
  // ETF identity tables, so an unguarded join could cross-match). The
  // per-type CTEs / joins / COALESCE list ride fragments of the sql view
  // data_viz/api/routes/monitor/src_audit_rows — their positional params
  // ($4..) are variable-arity, so the params stay caller-assembled
  // ($1..$3 are the route's own filter/limit params, bound by the fixed
  // template body).
  const servedTypes: AuditType[] = unfiltered
    ? [...AUDIT_TYPES]
    : [srcTypeRaw as AuditType];
  const liveCtes = servedTypes
    .map((t) => AUDIT_LIVE_LAST_DATE[t].cte)
    .join(", ");
  const liveJoins = servedTypes
    .map((t, i) => {
      const live = AUDIT_LIVE_LAST_DATE[t];
      return `LEFT JOIN ${live.cteName}
               ON ${live.cteName}.code = a.code
              AND ${live.cteName}.last_date IS NOT NULL
              AND a.src_type = $${4 + i}`;
    })
    .join("\n       ");
  const lastDateExpr = `COALESCE(${servedTypes
    .map((t) => `${AUDIT_LIVE_LAST_DATE[t].cteName}.last_date`)
    .join(", ")}, a.last_date::text)`;
  const rows = await queryRows<SrcDataAuditRow>(
    renderSqlView("data_viz/api/routes/monitor/src_audit_rows", {
      src_type_decode: sqlFrag(labelDecodeSql("src_type", "a.src_type")),
      live_ctes: sqlFrag(liveCtes),
      last_date_expr: sqlFrag(lastDateExpr),
      live_joins: sqlFrag(liveJoins),
    }).sql,
    [
      srcTypeCode,
      q,
      limit,
      ...servedTypes.map((t) => AUDIT_LIVE_LAST_DATE[t].typeCode),
    ],
  );
  const body: SrcDataAuditResponse = {
    success: true,
    generatedAt: new Date().toISOString(),
    counts,
    rows: rows.map((r) => ({
      srcType: decodeLabel("src_type", r.src_type) ?? String(r.src_type),
      code: r.code,
      name: r.name,
      exchange: r.exchange,
      board: decodeLabel("board", r.board),
      nDays: r.n_days,
      firstDate: r.first_date,
      lastDate: r.last_date,
      updatedAt: r.updated_at.toISOString(),
    })),
  };
  res.json(body);
}));

export default router;
