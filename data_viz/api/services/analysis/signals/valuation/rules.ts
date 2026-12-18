/**
 * Valuation RULES + PERFORMANCE service — the rule layer of the Analysis
 * Signals "Valuation" page (2026-12-06), modelled on the signal tier's
 * rules + performance: the RULES panel above the chart and the
 * PERFORMANCE HISTORY below it. The family configuration of the shared
 * forecast serving core (`../_forecast.js`, 2026-12-14 user-directed
 * "refactor and simplify analysis signals risks to reference valuation
 * rules").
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
  normalizeValuationSecKey,
  valuationTypeCode,
  type ValuationSecKey,
} from "./_key.js";

const RULES_VIEW = "data_viz/api/services/analysis/signals/valuation/rules/list";
const LATEST_VIEW =
  "data_viz/api/services/analysis/signals/valuation/performance/latest";
const HISTORY_VIEW =
  "data_viz/api/services/analysis/signals/valuation/performance/history";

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
   *  valuation type (null = no curve yet). */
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
  side: number | string | null;
  side_label: string | null;
  date: string;
  horizon_rows: number | string | null;
  fwd_high: number | string | null;
  fwd_high_rows: number | string | null;
  fwd_low_rows: number | string | null;
  fwd_low: number | string | null;
  fwd_rows: number | string | null;
  rule_params: unknown;
  created_at: Date | string;
}

const VALUATION_SIDES = ["cheap", "expensive"] as const;

/** The shared unit reader narrowed to the valuation payload's own union
 *  — the old family reader's exact mapping (bp or pct; a `pp` gauge is
 *  the risks vocabulary, no valuation document declares it). */
const valuationMeasureUnit = (
  doc: ForecastRuleDocumentLike | null,
  target?: string,
): ValuationPerformanceRow["unit"] => {
  const unit = measureUnit(doc, target);
  return unit === "pp" ? "pct" : unit;
};

const mapRuleRow = (r: DbRuleRow): MappedRuleRow => ({
  typeCode: r.valuation_type,
  subTypeCode: r.valuation_sub_type,
  type: r.valuation_type_label ?? String(r.valuation_type),
  subType: r.valuation_sub_type_label ?? String(r.valuation_sub_type),
  isGeneral: r.is_general,
  ruleEntry: r.rule_entry,
  rules: r.rules,
  params: r.params,
  updatedAt: r.updated_at,
  curveLastDate: r.curve_last_date,
});

const mapSnapshotRow = (r: DbSnapshotRow): MappedSnapshotRow => ({
  subTypeLabel: r.valuation_sub_type_label,
  subTypeRaw: r.valuation_sub_type,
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

/** One run row off the view. */
const toSnapshot = (
  r: MappedSnapshotRow,
  unit: ValuationPerformanceRow["unit"],
): ValuationPerformanceRow => {
  const core = coreSnapshot(r, unit, VALUATION_SIDES);
  return {
    date: core.date,
    valuation_sub_type: core.sub_type,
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

/** One rule off its pair + the latest date's run per (target, horizon) —
 *  both targets ride (the Evidence cell renders the curve target's rows;
 *  the details + the history panel show both). */
function toRule(pair: RulePair, evidence: DbSnapshotRow[]): ValuationRule {
  const document = ruleDocumentOf<ValuationRuleDocument>(pair.general?.rules);
  return {
    valuation_type: pair.type,
    valuation_sub_type: pair.subType,
    rule_entry: (pair.own ?? pair.general)?.ruleEntry ?? "",
    document,
    params: ruleEffectiveParams(pair),
    has_code_params: pair.own !== null,
    // the curve's newest date rides the raw column value (the payload
    // is the driver's own — a date string or the parsed Date object)
    curve_last_date: (pair.curveLastDate ?? null) as ValuationRule["curve_last_date"],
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
          valuationMeasureUnit(
            document as ForecastRuleDocumentLike | null,
            snapshotTarget(raw.target_label),
          ),
        );
      }),
    updated_at: ruleUpdatedAt(pair),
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
  return pairRuleRows(ruleRows.map(mapRuleRow)).map((pair) =>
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
        (t) =>
          [`${r.valuation_sub_type}|${t}`, valuationMeasureUnit(r.document, t)] as const,
      ),
    ),
  );
  return {
    sec_type: key.secType,
    code: key.code,
    valuation_type: valuationType,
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
