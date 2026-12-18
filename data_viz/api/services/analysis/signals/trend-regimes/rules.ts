/**
 * Trends & Regimes RULES service — the rule layer of the Analysis Signals
 * "Trends & Regimes" page (2026-12-14, user-directed "in analysis signal
 * add a new card metadata, which is to describe the day signal meta ...
 * both have existing data in DB, import them as the underlying to
 * display, no duplicate computation, but need to write rules (reference
 * valuation rules)"; the tier renamed from "metadata" 2026-12-16),
 * modelled on the Valuation page's rules service.
 *
 * analysis_signals.trend_regimes_rules holds, per (code, sec_type,
 * trend_regime_type, trend_regime_sub_type) — a trend-regime RULE is that
 * type / sub type pair:
 *   • the GENERAL row (code '*') — written by the
 *     analysis.analysis_signals.trend_regimes pipeline on every run: the
 *     rule DOCUMENT (rules JSONB — the rule's UNDERLYING, the EXISTING
 *     store the page displays, the day STATES it takes and how the rule
 *     is read) and its params. The rules ship with NO params.
 *   • a PER-CODE row — the grain allows a security's own params (params
 *     JSONB only; rules NULL). It has NO WRITER: a trend-regime rule
 *     adapts no parameter — there is no write path here.
 * The EFFECTIVE rule = the general document with the general params
 * overlaid by the code's (mergeParams).
 *
 * THE EVIDENCE is read off the underlying's STORED day rows (days.ts —
 * nothing computed): the underlying's newest date, the latest day's state
 * with the rows it has held, and each state's share of the days. The page
 * has no forecast and no performance table — a trend-regime rule
 * describes the day, it fires nothing.
 *
 * Views: sql_views/data_viz/api/services/analysis/signals/trend-regimes/
 * {rules/list, series/*}.
 */
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { labelDecodeSql } from "@api/services/infra/label-codes";
import type { QueryResultRow } from "pg";
import type {
  TrendRegimesRule,
  TrendRegimesRuleDocument,
  TrendRegimesRulesResponse,
  TrendRegimesStateShare,
} from "@shared/types";
import {
  isPlainObject,
  newest,
  toIso,
  toJsonObject,
} from "../valuation/_key.js";
import type { TrendRegimesSecKey } from "./_key.js";
import { normalizeTrendRegimesSecKey } from "./_key.js";
import {
  latestState,
  readDays,
  stateShares,
  type TrendRegimesDay,
} from "./days.js";
import { durationAudit } from "./duration.js";

const RULES_VIEW =
  "data_viz/api/services/analysis/signals/trend-regimes/rules/list";

const NO_DAYS: TrendRegimesDay[] = [];
const NO_SHARES: TrendRegimesStateShare[] = [];

/**
 * The general params overlaid with a security's own — the ONE merge of
 * the rule layer (the Valuation rules service's mergeParams). Only the
 * general rule's keys come out: a key the general rule does not carry
 * never leaks into the effective rule.
 */
function mergeParams(
  general: Record<string, unknown>,
  code: Record<string, unknown> | null,
): Record<string, unknown> {
  if (code === null) return general;
  const out: Record<string, unknown> = {};
  for (const key of Object.keys(general)) {
    out[key] = code[key] === undefined ? general[key] : code[key];
  }
  return out;
}

interface DbRuleRow extends QueryResultRow {
  trend_regime_type: number;
  trend_regime_type_label: string | null;
  trend_regime_sub_type: number;
  trend_regime_sub_type_label: string | null;
  is_general: boolean;
  rule_entry: string;
  rules: unknown;
  params: unknown;
  updated_at: Date | string;
}

/** One rule's rows — the (trend_regime_type, trend_regime_sub_type)
 *  pair. */
interface RulePair {
  /** The label codes. */
  typeCode: number;
  subTypeCode: number;
  /** The decoded vocabulary words (the raw code when the label is missing). */
  trendRegimeType: string;
  trendRegimeSubType: string;
  general: DbRuleRow | null;
  own: DbRuleRow | null;
}

/** The rule rows off the view, paired per (trend_regime_type,
 *  trend_regime_sub_type) in the view's order. */
function pairRows(rows: DbRuleRow[]): RulePair[] {
  const pairs = new Map<string, RulePair>();
  for (const r of rows) {
    const key = `${r.trend_regime_type}|${r.trend_regime_sub_type}`;
    let pair = pairs.get(key);
    if (pair === undefined) {
      pair = {
        typeCode: r.trend_regime_type,
        subTypeCode: r.trend_regime_sub_type,
        trendRegimeType:
          r.trend_regime_type_label ?? String(r.trend_regime_type),
        trendRegimeSubType:
          r.trend_regime_sub_type_label ?? String(r.trend_regime_sub_type),
        general: null,
        own: null,
      };
      pairs.set(key, pair);
    }
    if (r.is_general === true) pair.general = r;
    else pair.own = r;
  }
  return [...pairs.values()];
}

/** The GENERAL row's document, shape-checked: a document without its
 *  meaning / underlying / reading reads as null (not built) rather than
 *  guessing. */
function toRuleDocument(v: unknown): TrendRegimesRuleDocument | null {
  const obj = toJsonObject(v);
  return obj !== null && typeof obj.meaning === "string" &&
      isPlainObject(obj.underlying) && isPlainObject(obj.reading)
    ? (obj as unknown as TrendRegimesRuleDocument)
    : null;
}

/** One rule off its pair + the evidence read off its underlying's day
 *  rows (the newest date, the latest state + its run, each state's share
 *  of the days — nothing computed). */
function toRule(
  pair: RulePair,
  days: readonly TrendRegimesDay[],
): TrendRegimesRule {
  const generalParams = toJsonObject(pair.general?.params) ?? {};
  const ownParams = pair.own ? toJsonObject(pair.own?.params) ?? {} : null;
  const document = toRuleDocument(pair.general?.rules);
  const stateOrder = document?.reading.states.map((s) => s.label) ?? [];
  const audit = durationAudit(days, stateOrder);
  return {
    trend_regime_type: pair.trendRegimeType,
    trend_regime_sub_type: pair.trendRegimeSubType,
    rule_entry: (pair.own ?? pair.general)?.rule_entry ?? "",
    document,
    params: mergeParams(generalParams, ownParams),
    has_code_params: ownParams !== null,
    series_last_date: days.length > 0 ? days[days.length - 1].date : null,
    latest: latestState(days),
    states: stateOrder.length > 0 ? stateShares(days, stateOrder) : NO_SHARES,
    duration_audit: audit.stats,
    audit_window_days: audit.window_days,
    updated_at: newest(
      toIso(pair.general?.updated_at),
      toIso(pair.own?.updated_at),
    ),
  };
}

/** The rules of one security WITH each rule's underlying day rows: the
 *  rule rows paired, then every distinct sub type's store read once (in
 *  parallel). Shared by the rules and the series readers. */
export async function loadRulesWithDays(
  key: TrendRegimesSecKey,
): Promise<{
  rules: TrendRegimesRule[];
  daysBySub: Map<string, TrendRegimesDay[]>;
}> {
  const ruleRows = await querySqlView<DbRuleRow>(RULES_VIEW, {
    sec_type: key.secTypeCode,
    codes: key.codes,
    type_decode: sqlFrag(
      labelDecodeSql("trend_regime_type", "r.trend_regime_type"),
    ),
    sub_type_decode: sqlFrag(
      labelDecodeSql("trend_regime_sub_type", "r.trend_regime_sub_type"),
    ),
  });
  const pairs = pairRows(ruleRows);
  const subTypes = [...new Set(pairs.map((p) => p.trendRegimeSubType))];
  const daysBySub = new Map<string, TrendRegimesDay[]>(
    await Promise.all(
      subTypes.map(async (sub) => [sub, await readDays(key, sub)] as const),
    ),
  );
  const rules = pairs.map((pair) =>
    toRule(pair, daysBySub.get(pair.trendRegimeSubType) ?? NO_DAYS)
  );
  return { rules, daysBySub };
}

/** Every rule of one (sec_type, code) — all trend-regime types — with
 *  each rule's evidence off its underlying's stored day rows. */
export async function loadTrendRegimesRules(
  key: TrendRegimesSecKey,
): Promise<TrendRegimesRule[]> {
  return (await loadRulesWithDays(key)).rules;
}

/** GET /api/analysis/signals/trend-regimes/rules?sec_type=…&code=… —
 *  every rule of one security (the rules panel + the type picker's
 *  options). */
export async function getTrendRegimesRules(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): Promise<TrendRegimesRulesResponse> {
  const key = normalizeTrendRegimesSecKey(rawSecType, rawCode);
  return {
    sec_type: key.secType,
    code: key.code,
    rules: await loadTrendRegimesRules(key),
  };
}
