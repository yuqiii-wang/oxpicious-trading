/**
 * Signals Risks RULES + PERFORMANCE service — the family configuration
 * of the shared forecast serving core (`../_forecast.js`, 2026-12-14
 * user-directed "refactor and simplify analysis signals risks to
 * reference valuation rules").
 *
 * Reads analysis_signals.risk_rules (general + per-code params merge) and
 * analysis_signals.risk_performance (dated month-end forecast runs across
 * 1y / 2y / 3y / 5y on both curve and underlying targets).
 *
 * Views: sql_views/data_viz/api/services/analysis/signals/risks/
 * {rules/list, performance/latest, performance/history}.
 */
import { formatDate } from "@api/lib/db";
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
  coreSnapshot,
  type ForecastRuleDocumentLike,
  type MappedRuleRow,
  type MappedSnapshotRow,
  measureUnit,
  pairRuleRows,
  ruleDocumentOf,
  ruleEffectiveParams,
  ruleUpdatedAt,
  type RulePair,
  snapshotOrder,
  snapshotTarget,
} from "../_forecast.js";
import {
  normalizeRiskSecKey,
  riskTypeCode,
  type RiskSecKey,
} from "./_key.js";

const RULES_VIEW = "data_viz/api/services/analysis/signals/risks/rules/list";
const LATEST_VIEW =
  "data_viz/api/services/analysis/signals/risks/performance/latest";
const HISTORY_VIEW =
  "data_viz/api/services/analysis/signals/risks/performance/history";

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

const RISK_SIDES = ["high", "low"] as const;

const mapRuleRow = (r: DbRuleRow): MappedRuleRow => ({
  typeCode: r.risk_type,
  subTypeCode: r.risk_sub_type,
  type: r.risk_type_label ?? String(r.risk_type),
  subType: r.risk_sub_type_label ?? String(r.risk_sub_type),
  isGeneral: r.is_general,
  ruleEntry: r.rule_entry,
  rules: r.rules,
  params: r.params,
  updatedAt: r.updated_at,
  curveLastDate: r.curve_last_date,
});

const mapSnapshotRow = (r: DbSnapshotRow): MappedSnapshotRow => ({
  subTypeLabel: r.risk_sub_type_label,
  subTypeRaw: r.risk_sub_type,
  targetLabel: r.target_label,
  horizon: r.horizon,
  horizonLabel: r.horizon_label,
  sideLabel: r.side_label,
  date: r.date,
  horizonRows: r.horizon_rows,
  fwdHigh: r.fwd_high,
  fwdHighRows: r.fwd_high_rows,
  fwdLow: r.fwd_low,
  fwdLowRows: r.fwd_low_rows,
  fwdRows: r.fwd_rows,
  ruleParams: r.rule_params,
  createdAt: r.created_at,
});

const toSnapshot = (
  r: MappedSnapshotRow,
  unit: RiskPerformanceRow["unit"],
): RiskPerformanceRow => {
  const core = coreSnapshot(r, unit, RISK_SIDES);
  return {
    date: core.date,
    risk_sub_type: core.sub_type,
    target: core.target,
    horizon: core.horizon,
    horizon_rows: core.horizon_rows,
    side: core.side,
    unit: core.unit,
    fwd_high: core.fwd_high,
    fwd_high_rows: core.fwd_high_rows,
    fwd_low: core.fwd_low,
    fwd_low_rows: core.fwd_low_rows,
    fwd_rows: core.fwd_rows,
    rule_params: core.rule_params,
    created_at: core.created_at,
  };
};

function toRule(pair: RulePair, evidence: DbSnapshotRow[]): RiskRule {
  const document = ruleDocumentOf<RiskRuleDocument>(pair.general?.rules);
  return {
    risk_type: pair.type,
    risk_sub_type: pair.subType,
    rule_entry: (pair.own ?? pair.general)?.ruleEntry ?? "",
    document,
    params: ruleEffectiveParams(pair),
    has_code_params: pair.own !== null,
    // the risks payload formats the curve's newest date (formatDate on
    // the raw column value — a date string or the driver's Date object)
    curve_last_date:
      pair.curveLastDate == null ? null : formatDate(pair.curveLastDate),
    performance: [...evidence]
      .sort(
        (a, b) =>
          snapshotOrder(a.target_label, a.horizon) -
          snapshotOrder(b.target_label, b.horizon),
      )
      .map((raw) => {
        const r = mapSnapshotRow(raw);
        return toSnapshot(
          r,
          measureUnit(
            document as ForecastRuleDocumentLike | null,
            snapshotTarget(raw.target_label),
          ),
        );
      }),
    updated_at: ruleUpdatedAt(pair),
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
  return pairRuleRows(ruleRows.map(mapRuleRow)).map((pair) =>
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
  // the measures' unit rides the rule document of each snapshot's sub
  // type, PER TARGET (the underlying's own change unit — see measureUnit)
  const unitBySubTarget = new Map<string, RiskPerformanceRow["unit"]>(
    rules.flatMap((r) =>
      ["curve", "underlying"].map(
        (t) =>
          [`${r.risk_sub_type}|${t}`, measureUnit(r.document, t)] as const,
      ),
    ),
  );
  return {
    sec_type: key.secType,
    code: key.code,
    risk_type: riskType,
    rows: rows.map((raw) => {
      const r = mapSnapshotRow(raw);
      const target = snapshotTarget(raw.target_label);
      return toSnapshot(
        r,
        unitBySubTarget.get(`${r.subTypeLabel ?? String(r.subTypeRaw)}|${target}`) ??
          "pct",
      );
    }),
  };
}
