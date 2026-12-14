/**
 * Signals Risks RULES + PERFORMANCE service — mirrors
 * signals/valuation/rules.ts.
 *
 * Reads analysis_signals.risk_rules (general + per-code params merge) and
 * analysis_signals.risk_performance (dated month-end forecast runs across
 * 1y / 2y / 3y / 5y on both curve and underlying targets).
 *
 * Views: sql_views/data_viz/api/services/analysis/signals/risks/
 * {rules/list, performance/latest, performance/history}.
 */
import { formatDate, toNum } from "@api/lib/db";
import { querySqlView, sqlFrag } from "@api/lib/sql-views";
import { labelDecodeSql } from "@api/services/infra/label-codes";
import type { QueryResultRow } from "pg";
import type {
  RiskPerformanceResponse,
  RiskPerformanceRow,
  RiskRule,
  RiskRuleDocument,
  RiskRulesResponse,
} from "@shared/types";
import {
  isPlainObject,
  newest,
  normalizeRiskSecKey,
  riskTypeCode,
  toIso,
  toJsonObject,
  type RiskSecKey,
} from "./_key.js";

const RULES_VIEW = "data_viz/api/services/analysis/signals/risks/rules/list";
const LATEST_VIEW =
  "data_viz/api/services/analysis/signals/risks/performance/latest";
const HISTORY_VIEW =
  "data_viz/api/services/analysis/signals/risks/performance/history";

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
  risk_type: number;
  risk_type_label: string | null;
  risk_sub_type: number;
  risk_sub_type_label: string | null;
  is_general: boolean;
  rule_entry: string;
  rules: unknown;
  params: unknown;
  updated_at: Date | string;
  curve_last_date: string | null;
}

interface DbSnapshotRow extends QueryResultRow {
  risk_type?: number | string;
  risk_sub_type: number | string;
  risk_sub_type_label: string | null;
  target?: number | string;
  target_label?: string | null;
  horizon: number | string;
  horizon_label: string | null;
  side: number | string | null;
  side_label: string | null;
  date: string;
  horizon_rows: number | string | null;
  fwd_high: number | string | null;
  fwd_low: number | string | null;
  fwd_high_rows: number | string | null;
  fwd_low_rows: number | string | null;
  fwd_rows: number | string | null;
  rule_params: unknown;
  created_at: Date | string;
}

export function measureUnit(
  doc: RiskRuleDocument | null,
  target?: string,
): RiskPerformanceRow["unit"] {
  if (doc == null) return "pct";
  const unit = target === "underlying"
    ? doc.evaluation.underlying?.change_unit
    : doc.evaluation.change_unit;
  return unit === "bp" ? "bp" : unit === "pp" ? "pp" : "pct";
}

function toLocalDateTime(v: unknown): string | null {
  if (v == null) return null;
  let at: Date;
  if (v instanceof Date) {
    at = v;
  } else {
    const text = String(v).trim().replace(" ", "T");
    at = new Date(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(text) ? text : `${text}Z`);
  }
  if (Number.isNaN(at.getTime())) return String(v);
  return at
    .toLocaleString("sv-SE", { timeZone: "Asia/Shanghai", hour12: false })
    .slice(0, 16);
}

const snapshotOrder = (r: DbSnapshotRow): number =>
  (r.target_label === "underlying" ? 100 : 0) + (Number(r.horizon) || 0);

function toSnapshot(
  r: DbSnapshotRow,
  unit: RiskPerformanceRow["unit"],
): RiskPerformanceRow {
  return {
    date: formatDate(r.date),
    risk_sub_type: r.risk_sub_type_label ?? String(r.risk_sub_type),
    target: (r.target_label === "underlying"
      ? "underlying"
      : "curve") as RiskPerformanceRow["target"],
    horizon: r.horizon_label ?? String(r.horizon),
    horizon_rows: toNum(r.horizon_rows) ?? 0,
    side: r.side_label === "high" || r.side_label === "low"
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

interface RulePair {
  typeCode: number;
  subTypeCode: number;
  riskType: string;
  riskSubType: string;
  curveLastDate: string | null;
  general: DbRuleRow | null;
  own: DbRuleRow | null;
}

function pairRows(rows: DbRuleRow[]): RulePair[] {
  const pairs = new Map<string, RulePair>();
  for (const r of rows) {
    const key = `${r.risk_type}|${r.risk_sub_type}`;
    let pair = pairs.get(key);
    if (pair === undefined) {
      pair = {
        typeCode: r.risk_type,
        subTypeCode: r.risk_sub_type,
        riskType: r.risk_type_label ?? String(r.risk_type),
        riskSubType: r.risk_sub_type_label ?? String(r.risk_sub_type),
        curveLastDate: r.curve_last_date ? formatDate(r.curve_last_date) : null,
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

function toRuleDocument(v: unknown): RiskRuleDocument | null {
  const obj = toJsonObject(v);
  return obj !== null && typeof obj.meaning === "string" &&
    isPlainObject(obj.curve)
    ? (obj as unknown as RiskRuleDocument)
    : null;
}

function toRule(pair: RulePair, evidence: DbSnapshotRow[]): RiskRule {
  const generalParams = toJsonObject(pair.general?.params) ?? {};
  const ownParams = pair.own ? toJsonObject(pair.own?.params) ?? {} : null;
  const document = toRuleDocument(pair.general?.rules);
  return {
    risk_type: pair.riskType,
    risk_sub_type: pair.riskSubType,
    rule_entry: (pair.own ?? pair.general)?.rule_entry ?? "",
    document,
    params: mergeParams(generalParams, ownParams),
    has_code_params: ownParams !== null,
    curve_last_date: pair.curveLastDate,
    performance: [...evidence]
      .sort((a, b) => snapshotOrder(a) - snapshotOrder(b))
      .map((r) => {
        const target = r.target_label === "underlying" ? "underlying" : "curve";
        return toSnapshot(r, measureUnit(document, target));
      }),
    updated_at: newest(
      toIso(pair.general?.updated_at),
      toIso(pair.own?.updated_at),
    ),
  };
}

export async function loadRiskRules(key: RiskSecKey): Promise<RiskRule[]> {
  const [ruleRows, evidenceRows] = await Promise.all([
    querySqlView<DbRuleRow>(RULES_VIEW, {
      sec_type: key.secTypeCode,
      codes: key.codes,
      type_decode: sqlFrag(labelDecodeSql("risk_type", "r.risk_type")),
      sub_type_decode: sqlFrag(
        labelDecodeSql("risk_sub_type", "r.risk_sub_type"),
      ),
    }),
    querySqlView<DbSnapshotRow>(LATEST_VIEW, {
      sec_type: key.secTypeCode,
      codes: key.codes,
      sub_type_decode: sqlFrag(
        labelDecodeSql("risk_sub_type", "p.risk_sub_type"),
      ),
      horizon_decode: sqlFrag(labelDecodeSql("risk_horizon", "p.horizon")),
      side_decode: sqlFrag(labelDecodeSql("risk_side", "p.side")),
      target_decode: sqlFrag(labelDecodeSql("risk_target", "p.target")),
    }),
  ]);
  const evidenceByKey = new Map<string, DbSnapshotRow[]>();
  for (const e of evidenceRows) {
    const k = `${e.risk_type}|${e.risk_sub_type}`;
    const list = evidenceByKey.get(k);
    if (list === undefined) evidenceByKey.set(k, [e]);
    else list.push(e);
  }
  return pairRows(ruleRows).map((pair) =>
    toRule(pair, evidenceByKey.get(`${pair.typeCode}|${pair.subTypeCode}`) ?? [])
  );
}

export async function getRiskRules(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
): Promise<RiskRulesResponse> {
  const key = normalizeRiskSecKey(rawSecType, rawCode);
  return {
    sec_type: key.secType,
    code: key.code,
    rules: await loadRiskRules(key),
  };
}

export async function getRiskPerformance(
  rawSecType: string | undefined | null,
  rawCode: string | undefined | null,
  rawRiskType: string | undefined | null,
): Promise<RiskPerformanceResponse> {
  const key = normalizeRiskSecKey(rawSecType, rawCode);
  const { riskType, typeCode } = riskTypeCode(rawRiskType);
  const [rows, rules] = await Promise.all([
    querySqlView<DbSnapshotRow>(HISTORY_VIEW, {
      sec_type: key.secTypeCode,
      codes: key.codes,
      risk_type: typeCode,
      sub_type_decode: sqlFrag(
        labelDecodeSql("risk_sub_type", "p.risk_sub_type"),
      ),
      horizon_decode: sqlFrag(labelDecodeSql("risk_horizon", "p.horizon")),
      side_decode: sqlFrag(labelDecodeSql("risk_side", "p.side")),
      target_decode: sqlFrag(labelDecodeSql("risk_target", "p.target")),
    }),
    loadRiskRules(key),
  ]);
  const unitBySubTarget = new Map<string, RiskPerformanceRow["unit"]>(
    rules.flatMap((r) =>
      ["curve", "underlying"].map(
        (t) => [`${r.risk_sub_type}|${t}`, measureUnit(r.document, t)] as const,
      ),
    ),
  );
  return {
    sec_type: key.secType,
    code: key.code,
    risk_type: riskType,
    rows: rows.map((r) => {
      const sub = r.risk_sub_type_label ?? String(r.risk_sub_type);
      const target = r.target_label === "underlying" ? "underlying" : "curve";
      return toSnapshot(r, unitBySubTarget.get(`${sub}|${target}`) ?? "pct");
    }),
  };
}
