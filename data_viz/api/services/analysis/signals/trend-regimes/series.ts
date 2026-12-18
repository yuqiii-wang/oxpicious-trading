/**
 * Trends & Regimes SERIES service — ONE DAY-STATE SERIES PER RULE of the
 * picked trend-regime type: the stored day states of the rule's
 * UNDERLYING (imported, never recomputed — days.ts reads the owning
 * pipeline's table) plus the same-state RUNS the history panel lists
 * below the chart, and the security's daily CLOSES (the chart's close
 * lane — the price context behind the states, off the sec_type's own
 * bars source). The page only maps and renders (the client computes
 * nothing).
 *
 * The response is the PARENT panel's one fetch — the chart lanes, the
 * rules panel's evidence and the history table read the same series (never
 * a chart-side fetch of its own).
 *
 * Views: sql_views/data_viz/api/services/analysis/signals/trend-regimes/
 * series/{trend, regime, alignment, close}.
 */
import type { QueryResultRow } from "pg";
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { LABEL_CODE } from "@api/services/infra/label-codes";
import type {
  TrendRegimesClosePoint,
  TrendRegimesSecType,
  TrendRegimesSeriesResponse,
} from "@shared/types";
import {
  trendRegimeTypeCode,
  normalizeTrendRegimesSecKey,
  type TrendRegimesSecKey,
} from "./_key.js";
import type { TrendRegimesDay } from "./days.js";
import { stateRuns } from "./days.js";
import { durationAudit } from "./duration.js";
import { loadRulesWithDays } from "./rules.js";

const NO_DAYS: TrendRegimesDay[] = [];
const VIEW_ROOT =
  "data_viz/api/services/analysis/signals/trend-regimes/series/";

/** Per-sec_type bars source of the close lane — the pipeline's own bars
 *  tables, read-only (no new storage). The equity sec_types read the raw
 *  close column keyed on code; the industry composite reads the pool-'all'
 *  slice's rebased-to-100 mean close keyed on industry_id. */
const CLOSE_SOURCE: Record<
  TrendRegimesSecType,
  { table: string; codeCol: string; column: string; extraWhere: string }
> = {
  index: {
    table: "stats.index_basic_stats",
    codeCol: "b.code",
    column: "b.close",
    extraWhere: "TRUE",
  },
  etf: {
    table: "stats.etf_basic_stats",
    codeCol: "b.code",
    column: "b.close",
    extraWhere: "TRUE",
  },
  stock: {
    table: "stats.stock_basic_stats",
    codeCol: "b.code",
    column: "b.close",
    extraWhere: "TRUE",
  },
  industry: {
    table: "stats.industry_basic_stats",
    codeCol: "b.industry_id",
    column: "b.mean_close",
    extraWhere: `b.pool_size = ${LABEL_CODE.pool_size.all} AND b.aggregation_src = ${LABEL_CODE.aggregation_src.all}`,
  },
};

interface DbCloseRow extends QueryResultRow {
  date: string | Date;
  close: number | string | null;
}

/** The security's daily closes for the chart's close lane, oldest first
 *  (every session the bars source holds — not just the day-state rows;
 *  empty = the source carries none, the lane is omitted, never an
 *  error). */
async function readCloses(
  key: TrendRegimesSecKey,
): Promise<TrendRegimesClosePoint[]> {
  const src = CLOSE_SOURCE[key.secType];
  const rows = await querySqlView<DbCloseRow>(`${VIEW_ROOT}close`, {
    codes: key.codes,
    bars_table: sqlFrag(src.table),
    code_expr: sqlFrag(src.codeCol),
    close_expr: sqlFrag(src.column),
    scope_where: sqlFrag(src.extraWhere),
  });
  return rows.flatMap((r) => {
    const close = toNum(r.close);
    return close == null ? [] : [{ date: formatDate(r.date), close }];
  });
}

/** GET /api/analysis/signals/trend-regimes/series?sec_type=…&code=…&
 *  trend_regime_type=… — one series per rule of the picked trend-regime
 *  type (points oldest first, runs newest first) + the security's daily
 *  closes (the chart's close lane, oldest first). */
export async function getTrendRegimesSeries(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
  rawTrendRegimeType: string | undefined | null,
): Promise<TrendRegimesSeriesResponse> {
  const key = normalizeTrendRegimesSecKey(rawSecType, rawCode);
  const { trendRegimeType } = trendRegimeTypeCode(rawTrendRegimeType);
  const { rules, daysBySub } = await loadRulesWithDays(key);
  const [series, closes] = await Promise.all([
      Promise.resolve(
        rules
          .filter((rule) => rule.trend_regime_type === trendRegimeType)
          .map((rule) => {
            const doc = rule.document;
            const days = daysBySub.get(rule.trend_regime_sub_type) ?? NO_DAYS;
            const stateOrder = doc?.reading.states.map((s) => s.label) ?? [];
            const audit = durationAudit(days, stateOrder);
            return {
              trend_regime_sub_type: rule.trend_regime_sub_type,
              label: doc?.underlying.label ?? rule.trend_regime_sub_type,
              label_domain: doc?.underlying.label_domain ?? "",
              evidence_labels: doc?.underlying.evidence.map((e) => e.label) ?? [],
              points: days,
              runs: stateRuns(days).map((run, i) => ({
                ...run,
                ...(audit.runReadings[i] ?? {}),
              })),
              duration_audit: audit.stats,
              audit_window_days: audit.window_days,
              last_date: rule.series_last_date,
            };
          }),
      ),
    readCloses(key),
  ]);
  return {
    sec_type: key.secType,
    code: key.code,
    trend_regime_type: trendRegimeType,
    series,
    closes,
  };
}
