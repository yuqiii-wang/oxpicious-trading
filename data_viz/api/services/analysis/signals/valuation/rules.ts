/**
 * Valuation RULES + PERFORMANCE service — the rule layer of the Analysis
 * Signals "Valuation" page (2026-12-06), modelled on the signal tier's
 * rules + performance: the RULES panel above the chart and the
 * PERFORMANCE HISTORY below it.
 *
 * analysis_signals.valuation_rules holds, per (code, sec_type, valuation_type,
 * valuation_sub_type) — a valuation RULE is that type / sub type pair:
 *   • the GENERAL row (code '*') — written by the analysis.analysis_signals.valuation
 *     pipeline on every run: the rule DOCUMENT (rules JSONB — the
 *     rule's valuation CURVE, its reading and how the reading is tested)
 *     and its params. The rules ship with NO params as a start.
 *   • a PER-CODE row — the grain allows a security's own params (params
 *     JSONB only; rules NULL). It has NO WRITER: the forward-extremes
 *     evaluation adapts no parameter (it is fixed in the document) and
 *     the page carries no parameter input (user-directed 2026-12-06) —
 *     there is no write path here.
 * The EFFECTIVE rule = the general document with the general params
 * overlaid by the code's (mergeParams).
 *
 * analysis_signals.valuation_performance (the DATED FORECAST RUNS) is READ only.
 * THE RUN HISTORY IS A FORECAST MADE ON A HISTORY DATE (user-directed
 * 2026-12-07 "the run history per date should have forecast to future
 * 1,2,3,5y" / "the history run is for on a history date to do forecast" /
 * "remove legacy lookback implementation" / "ok to set empty if less than
 * one month"): a run stands on each MONTH END of the rule's own curve and
 * states, per (rule, TARGET, horizon 1y / 2y / 3y / 5y), the HIGH / LOW
 * the target curve reaches over the next horizon rows after that date
 * (a PE level with no benchmark and a benchmark-offset spread are
 * measured alike; the TARGET dim, 2026-12-07: curve = the rule's own
 * valuation curve, underlying = the security's underlying movement curve
 * with NO benchmark). Valuation does not trigger buy/sell — the run only
 * records the side (cheap / expensive) in force on its date. A forecast
 * is realized once its horizon has elapsed, live (the extremes so far)
 * before that, EMPTY while fewer than one month of rows follows the
 * date; nothing looks back (the zone-entry statistics are gone). The
 * LATEST date's run of each (target, horizon) rides its rule row (the
 * rules panel's Evidence renders the CURVE target's rows), and the whole
 * series is the page's performance history. A curve with no completed
 * month yet has no run — "not evaluated yet".
 *
 * Views: sql_views/data_viz/api/services/analysis/signals/valuation/
 * {rules/list, performance/latest, performance/history}.
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { labelDecodeSql } from "@api/services/infra/label-codes";
import type { QueryResultRow } from "pg";
import type {
  ValuationPerformanceResponse,
  ValuationPerformanceRow,
  ValuationRule,
  ValuationRuleDocument,
  ValuationRulesResponse,
} from "@shared/types";
import {
  isPlainObject,
  newest,
  normalizeValuationSecKey,
  toIso,
  toJsonObject,
  valuationTypeCode,
  type ValuationSecKey,
} from "./_key.js";

const RULES_VIEW = "data_viz/api/services/analysis/signals/valuation/rules/list";
const LATEST_VIEW =
  "data_viz/api/services/analysis/signals/valuation/performance/latest";
const HISTORY_VIEW =
  "data_viz/api/services/analysis/signals/valuation/performance/history";

/**
 * The general params overlaid with a security's own — the ONE merge of
 * the rule layer. Only the general rule's keys come out: a key the
 * general rule does not carry never leaks into the effective rule.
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
  valuation_type: number;
  valuation_type_label: string | null;
  valuation_sub_type: number;
  valuation_sub_type_label: string | null;
  is_general: boolean;
  rule_entry: string;
  rules: unknown;
  params: unknown;
  updated_at: Date | string;
  /** The security's newest analysis.valuation date of the rule's
   *  valuation type (a date string; null = no curve yet). */
  curve_last_date: string | null;
}

/** One dated forecast run row off either performance view. */
interface DbSnapshotRow extends QueryResultRow {
  valuation_type?: number | string;
  valuation_sub_type: number | string;
  valuation_sub_type_label: string | null;
  target?: number | string;
  target_label?: string | null;
  horizon: number | string;
  horizon_label: string | null;
  /** The side in force on the run's date (NULL = neither). */
  side: number | string | null;
  side_label: string | null;
  date: string;
  horizon_rows: number | string | null;
  fwd_high: number | string | null;
  /** The first-arrival offsets — the grid rows after the date at which
   *  the target FIRST reached fwd_high / fwd_low (2026-12-07). */
  fwd_high_rows: number | string | null;
  fwd_low_rows: number | string | null;
  fwd_rows: number | string | null;
  rule_params: unknown;
  created_at: Date | string;
}

/** The forecast's unit off the rule document, PER TARGET: the extremes
 *  are a % change of the curve's level vs the date (a ratio curve — a PE)
 *  or a bp change (a spread / premium curve already carrying its
 *  benchmark offset); the UNDERLYING target carries its own change unit
 *  (the rule document's underlying spec — the equity-bond premium is the
 *  bp-curve / pct-underlying combination). */
export function measureUnit(
  doc: ValuationRuleDocument | null,
  target?: string,
): ValuationPerformanceRow["unit"] {
  if (doc == null) return "pct";
  const unit = target === "underlying"
    ? doc.evaluation.underlying?.change_unit
    : doc.evaluation.change_unit;
  return unit === "bp" ? "bp" : "pct";
}

/** A TIMESTAMP WITHOUT time zone (Postgres stores it as a UTC wall
 *  clock) as "YYYY-MM-DD HH:mm" in Asia/Shanghai. */
function toLocalDateTime(v: unknown): string | null {
  if (v == null) return null;
  let at: Date;
  if (v instanceof Date) {
    at = v;
  } else {
    const text = String(v).trim().replace(" ", "T");
    // a zone-less text is UTC; an ISO text with its offset stays as is
    at = new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(text) ? text : `${text}Z`);
  }
  if (Number.isNaN(at.getTime())) return String(v);
  // sv-SE renders "YYYY-MM-DD HH:mm:ss"
  return at
    .toLocaleString("sv-SE", { timeZone: "Asia/Shanghai", hour12: false })
    .slice(0, 16);
}

/** The run row's sort key — the target (curve first) then the horizon
 *  code (the static.label_dim code order = curve..underlying, 1y..5y). */
const snapshotOrder = (r: DbSnapshotRow): number =>
  (r.target_label === "underlying" ? 100 : 0) + (Number(r.horizon) || 0);

/** One run row off the view. */
function toSnapshot(
  r: DbSnapshotRow,
  unit: ValuationPerformanceRow["unit"],
): ValuationPerformanceRow {
  return {
    date: formatDate(r.date),
    valuation_sub_type:
      r.valuation_sub_type_label ?? String(r.valuation_sub_type),
    target: (r.target_label === "underlying"
      ? "underlying"
      : "curve") as ValuationPerformanceRow["target"],
    horizon: r.horizon_label ?? String(r.horizon),
    horizon_rows: toNum(r.horizon_rows) ?? 0,
    side: r.side_label === "cheap" || r.side_label === "expensive"
      ? r.side_label
      : null,
    unit,
    fwd_high: toNum(r.fwd_high),
    fwd_high_rows: toNum(r.fwd_high_rows),
    fwd_low: toNum(r.fwd_low),
    fwd_low_rows: toNum(r.fwd_low_rows),
    fwd_rows: toNum(r.fwd_rows) ?? 0,
    rule_params: toJsonObject(r.rule_params) ?? {},
    created_at: toLocalDateTime(r.created_at),
  };
}

/** One rule's rows — the (valuation_type, valuation_sub_type) pair. */
interface RulePair {
  /** The label codes (the evidence join key). */
  typeCode: number;
  subTypeCode: number;
  /** The decoded vocabulary words (the raw code when the label is missing). */
  valuationType: string;
  valuationSubType: string;
  /** The security's curve of this rule: its newest date, null when the
   *  security carries no curve of the type. */
  curveLastDate: string | null;
  general: DbRuleRow | null;
  own: DbRuleRow | null;
}

/** The rule rows off the view, paired per (valuation_type,
 *  valuation_sub_type) in the view's order. */
function pairRows(rows: DbRuleRow[]): RulePair[] {
  const pairs = new Map<string, RulePair>();
  for (const r of rows) {
    const key = `${r.valuation_type}|${r.valuation_sub_type}`;
    let pair = pairs.get(key);
    if (pair === undefined) {
      pair = {
        typeCode: r.valuation_type,
        subTypeCode: r.valuation_sub_type,
        valuationType: r.valuation_type_label ?? String(r.valuation_type),
        valuationSubType: r.valuation_sub_type_label ?? String(r.valuation_sub_type),
        curveLastDate: r.curve_last_date || null,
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
 *  meaning / curve reads as null (not built) rather than guessing. */
function toRuleDocument(v: unknown): ValuationRuleDocument | null {
  const obj = toJsonObject(v);
  return obj !== null && typeof obj.meaning === "string" &&
    isPlainObject(obj.curve)
    ? (obj as unknown as ValuationRuleDocument)
    : null;
}

/** One rule off its pair + the latest date's run per (target, horizon) —
 *  both targets ride (the Evidence cell renders the curve target's rows;
 *  the details + the history panel show both). */
function toRule(
  pair: RulePair,
  evidence: DbSnapshotRow[],
): ValuationRule {
  const generalParams = toJsonObject(pair.general?.params) ?? {};
  const ownParams = pair.own ? toJsonObject(pair.own?.params) ?? {} : null;
  const document = toRuleDocument(pair.general?.rules);
  return {
    valuation_type: pair.valuationType,
    valuation_sub_type: pair.valuationSubType,
    rule_entry: (pair.own ?? pair.general)?.rule_entry ?? "",
    document,
    params: mergeParams(generalParams, ownParams),
    has_code_params: ownParams !== null,
    curve_last_date: pair.curveLastDate,
    performance: [...evidence]
      .sort((a, b) => snapshotOrder(a) - snapshotOrder(b))
      .map((r) => toSnapshot(r, measureUnit(document))),
    updated_at: newest(
      toIso(pair.general?.updated_at),
      toIso(pair.own?.updated_at),
    ),
  };
}

/** Every rule of one (sec_type, code) — all valuation types — with each
 *  rule's latest date's run per (horizon, side) merged as its evidence. Exported for the curves service (a type's curves are its
 *  rules' curves). */
export async function loadValuationRules(
  key: ValuationSecKey,
): Promise<ValuationRule[]> {
  const [ruleRows, evidenceRows] = await Promise.all([
    querySqlView<DbRuleRow>(RULES_VIEW, {
      sec_type: key.secTypeCode,
      codes: key.codes,
      type_decode: sqlFrag(
        labelDecodeSql("valuation_type", "r.valuation_type"),
      ),
      sub_type_decode: sqlFrag(
        labelDecodeSql("valuation_sub_type", "r.valuation_sub_type"),
      ),
    }),
    querySqlView<DbSnapshotRow>(LATEST_VIEW, {
      sec_type: key.secTypeCode,
      codes: key.codes,
      sub_type_decode: sqlFrag(
        labelDecodeSql("valuation_sub_type", "p.valuation_sub_type"),
      ),
      horizon_decode: sqlFrag(
        labelDecodeSql("valuation_horizon", "p.horizon"),
      ),
      side_decode: sqlFrag(labelDecodeSql("valuation_side", "p.side")),
      target_decode: sqlFrag(labelDecodeSql("valuation_target", "p.target")),
    }),
  ]);
  const evidenceByKey = new Map<string, DbSnapshotRow[]>();
  for (const e of evidenceRows) {
    const k = `${e.valuation_type}|${e.valuation_sub_type}`;
    const list = evidenceByKey.get(k);
    if (list === undefined) evidenceByKey.set(k, [e]);
    else list.push(e);
  }
  return pairRows(ruleRows).map((pair) =>
    toRule(pair, evidenceByKey.get(`${pair.typeCode}|${pair.subTypeCode}`) ?? [])
  );
}

/** GET /api/analysis/valuation/rules?sec_type=…&code=… — every rule of
 *  one security (the rules panel + the type picker's options). */
export async function getValuationRules(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): Promise<ValuationRulesResponse> {
  const key = normalizeValuationSecKey(rawSecType, rawCode);
  return {
    sec_type: key.secType,
    code: key.code,
    rules: await loadValuationRules(key),
  };
}

/** GET /api/analysis/valuation/performance?sec_type=…&code=…&
 *  valuation_type=… — the PERFORMANCE HISTORY of one valuation type's
 *  rules: the dated forecast runs (one per month end), newest first
 *  (empty until a curve has a completed month). */
export async function getValuationPerformance(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
  rawValuationType: string | undefined | null,
): Promise<ValuationPerformanceResponse> {
  const key = normalizeValuationSecKey(rawSecType, rawCode);
  const { valuationType, typeCode } = valuationTypeCode(rawValuationType);
  const [rows, rules] = await Promise.all([
    querySqlView<DbSnapshotRow>(HISTORY_VIEW, {
      sec_type: key.secTypeCode,
      codes: key.codes,
      valuation_type: typeCode,
      sub_type_decode: sqlFrag(
        labelDecodeSql("valuation_sub_type", "p.valuation_sub_type"),
      ),
      horizon_decode: sqlFrag(
        labelDecodeSql("valuation_horizon", "p.horizon"),
      ),
      side_decode: sqlFrag(labelDecodeSql("valuation_side", "p.side")),
      target_decode: sqlFrag(labelDecodeSql("valuation_target", "p.target")),
    }),
    loadValuationRules(key),
  ]);
  // the measures' unit rides the rule document of each snapshot's sub
  // type, PER TARGET (the underlying's own change unit — see measureUnit)
  const unitBySubTarget = new Map<string, ValuationPerformanceRow["unit"]>(
    rules.flatMap((r) =>
      ["curve", "underlying"].map(
        (t) => [`${r.valuation_sub_type}|${t}`, measureUnit(r.document, t)] as const,
      ),
    ),
  );
  return {
    sec_type: key.secType,
    code: key.code,
    valuation_type: valuationType,
    rows: rows.map((r) => {
      const sub = r.valuation_sub_type_label ?? String(r.valuation_sub_type);
      const target = r.target_label === "underlying" ? "underlying" : "curve";
      return toSnapshot(
        r,
        unitBySubTarget.get(`${sub}|${target}`) ?? "pct",
      );
    }),
  };
}
